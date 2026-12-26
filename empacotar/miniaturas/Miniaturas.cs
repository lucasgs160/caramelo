// A primeira página do PDF como miniatura no Explorador de Arquivos, com o cachorro na frente.
//
// O mesmo arquivo faz dois papéis:
// - componente: o Windows o carrega (no dllhost, nunca no próprio Explorador) e pede a miniatura;
// - programa: o componente o chama em outro processo, que lê o PDF e devolve o desenho.
//
// São dois processos porque o leitor de PDF do Windows derruba, ao encerrar, o processo em que desenhou. O programa
// se encerra sozinho antes disso. De quebra, um PDF malfeito nunca é lido dentro de um processo do Windows.
//
// Quando não há miniatura (senha, arquivo estragado, demora), o erro faz o Windows mostrar o ícone, documento.ico.
// Compilado por gerar.py com o compilador que vem no Windows, que só conhece o C# 5.
using System;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Drawing.Imaging;
using System.IO;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Runtime.InteropServices.ComTypes;
using System.Threading;
using Windows.Data.Pdf;
using Windows.Foundation;
using Windows.Storage.Streams;

[assembly: AssemblyTitle("Miniaturas do Caramelo")]
[assembly: AssemblyProduct("Caramelo")]
[assembly: AssemblyVersion("1.0.0.0")] // está no registro, escrito por caramelo.iss: não muda com a versão do Caramelo
[assembly: ComVisible(false)]

[ComImport, Guid("b824b49d-22ac-4161-ac8a-9916e8fa3f7f"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IInitializeWithStream
{
    void Initialize(IStream fluxo, uint modo);
}

[ComImport, Guid("e357fccd-a995-4576-b01f-234630154e96"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IThumbnailProvider
{
    void GetThumbnail(uint lado, out IntPtr imagem, out uint transparencia);
}

[ComVisible(true), ClassInterface(ClassInterfaceType.None), Guid("6D3B7E52-0C41-4F0B-9B0E-3B1F5C7A2E10")]
public class Miniatura : IInitializeWithStream, IThumbnailProvider
{
    const long Maior = 200 * 1000 * 1000; // o PDF inteiro passa pela memória
    const int Espera = 10000;
    IStream fluxo;

    void IInitializeWithStream.Initialize(IStream f, uint modo)
    {
        fluxo = f;
    }

    void IThumbnailProvider.GetThumbnail(uint lado, out IntPtr imagem, out uint transparencia)
    {
        byte[] png = Pedir(Ler(fluxo), (int)Math.Max(16, Math.Min(lado, 1024)));
        using (var mem = new MemoryStream(png))
        using (var b = new Bitmap(mem))
            imagem = ParaWindows(b);
        transparencia = 2; // WTSAT_ARGB
    }

    static byte[] Ler(IStream f)
    {
        System.Runtime.InteropServices.ComTypes.STATSTG s;
        f.Stat(out s, 1);
        if (s.cbSize <= 0 || s.cbSize > Maior)
            throw new InvalidDataException("tamanho");
        var tudo = new byte[s.cbSize];
        var parte = new byte[1 << 20];
        IntPtr lidos = Marshal.AllocCoTaskMem(4);
        try
        {
            for (int i = 0; i < tudo.Length;)
            {
                f.Read(parte, Math.Min(parte.Length, tudo.Length - i), lidos);
                int n = Marshal.ReadInt32(lidos);
                if (n <= 0)
                    throw new EndOfStreamException();
                System.Buffer.BlockCopy(parte, 0, tudo, i, n);
                i += n;
            }
        }
        finally
        {
            Marshal.FreeCoTaskMem(lidos);
        }
        return tudo;
    }

    /// Chama este mesmo arquivo como programa: o PDF vai pela entrada e o desenho volta pela saída.
    static byte[] Pedir(byte[] pdf, int lado)
    {
        var como = new ProcessStartInfo(typeof(Miniatura).Assembly.Location, lado.ToString())
        {
            UseShellExecute = false,
            CreateNoWindow = true,
            RedirectStandardInput = true,
            RedirectStandardOutput = true,
            WorkingDirectory = Environment.SystemDirectory
        };
        using (var p = Process.Start(como))
        {
            var volta = new MemoryStream();
            var t = new Thread(() =>
            {
                try
                {
                    using (var ida = p.StandardInput.BaseStream)
                        ida.Write(pdf, 0, pdf.Length);
                    p.StandardOutput.BaseStream.CopyTo(volta);
                }
                catch (IOException) { } // o programa saiu antes da hora: não há desenho
                catch (ObjectDisposedException) { }
            });
            t.IsBackground = true;
            t.Start();
            if (!t.Join(Espera))
            {
                try { p.Kill(); } catch (InvalidOperationException) { } catch (System.ComponentModel.Win32Exception) { }
                throw new TimeoutException();
            }
            if (volta.Length == 0)
                throw new InvalidDataException("sem miniatura");
            return volta.ToArray();
        }
    }

    [StructLayout(LayoutKind.Sequential)]
    struct Cabecalho
    {
        public int tamanho, largura, altura;
        public short planos, bits;
        public int compressao, bytes, ppmX, ppmY, usadas, importantes;
    }

    [DllImport("gdi32.dll")]
    static extern IntPtr CreateDIBSection(IntPtr dc, ref Cabecalho c, uint uso, out IntPtr pontos, IntPtr secao, uint inicio);

    static IntPtr ParaWindows(Bitmap b)
    {
        var c = new Cabecalho { tamanho = 40, largura = b.Width, altura = -b.Height, planos = 1, bits = 32 };
        IntPtr pontos, h = CreateDIBSection(IntPtr.Zero, ref c, 0, out pontos, IntPtr.Zero, 0);
        if (h == IntPtr.Zero)
            throw new OutOfMemoryException();
        var d = new BitmapData { Width = b.Width, Height = b.Height, Stride = b.Width * 4, PixelFormat = PixelFormat.Format32bppPArgb, Scan0 = pontos };
        b.LockBits(new Rectangle(0, 0, b.Width, b.Height), ImageLockMode.ReadOnly | ImageLockMode.UserInputBuffer, PixelFormat.Format32bppPArgb, d);
        b.UnlockBits(d);
        return h;
    }
}

static class Programa
{
    const float Cachorro = 0.57f; // parte do lado da miniatura
    // A página é desenhada neste tamanho e depois reduzida: direto no da miniatura, o leitor do Windows
    // transforma as letras pequenas em borrões pretos.
    const int Folha = 2048;

    [DllImport("kernel32.dll")]
    static extern bool TerminateProcess(IntPtr processo, uint codigo);
    [DllImport("kernel32.dll")]
    static extern IntPtr GetCurrentProcess();

    [MTAThread]
    static void Main(string[] args)
    {
        uint codigo = 1;
        try
        {
            int lado = args.Length == 1 ? int.Parse(args[0]) : 0;
            if (lado >= 16 && lado <= 1024)
            {
                var pdf = new MemoryStream();
                using (var ent = Console.OpenStandardInput())
                    ent.CopyTo(pdf);
                byte[] png = Desenhar(pdf.ToArray(), lado);
                using (var sai = Console.OpenStandardOutput())
                {
                    sai.Write(png, 0, png.Length);
                    sai.Flush();
                }
                codigo = 0;
            }
        }
        catch (Exception) { } // sem desenho, o Windows mostra o ícone
        TerminateProcess(GetCurrentProcess(), codigo); // ver o começo do arquivo
    }

    static void Esperar(IAsyncInfo i)
    {
        while (i.Status == AsyncStatus.Started)
            Thread.Sleep(1); // quem chamou encerra este processo se demorar
        if (i.Status != AsyncStatus.Completed)
            throw i.ErrorCode ?? new OperationCanceledException();
    }

    static byte[] Desenhar(byte[] pdf, int lado)
    {
        var fluxo = new InMemoryRandomAccessStream();
        var escreve = new DataWriter(fluxo);
        escreve.WriteBytes(pdf);
        Esperar(escreve.StoreAsync());
        fluxo.Seek(0);
        var abre = PdfDocument.LoadFromStreamAsync(fluxo);
        Esperar(abre);
        var pagina = abre.GetResults().GetPage(0);
        double l = pagina.Size.Width, a = pagina.Size.Height, k = lado * 0.94 / Math.Max(l, a);
        int pl = Math.Max(1, (int)(l * k)), pa = Math.Max(1, (int)(a * k));
        double grande = Folha / Math.Max(l, a);
        var saida = new InMemoryRandomAccessStream();
        Esperar(pagina.RenderToStreamAsync(saida, new PdfPageRenderOptions
        {
            DestinationWidth = (uint)Math.Max(1, l * grande),
            DestinationHeight = (uint)Math.Max(1, a * grande)
        }));
        var le = new DataReader(saida.GetInputStreamAt(0));
        Esperar(le.LoadAsync((uint)saida.Size));
        var bytes = new byte[saida.Size];
        le.ReadBytes(bytes);

        using (var b = new Bitmap(lado, lado, PixelFormat.Format32bppPArgb))
        using (var g = Graphics.FromImage(b))
        using (var im = Image.FromStream(new MemoryStream(bytes)))
        using (var cao = Image.FromStream(Assembly.GetExecutingAssembly().GetManifestResourceStream("cao.png")))
        using (var borda = new Pen(Color.FromArgb(0xBF, 0xA8, 0x8A), Math.Max(1f, lado / 128f)))
        {
            g.InterpolationMode = InterpolationMode.HighQualityBicubic;
            g.PixelOffsetMode = PixelOffsetMode.HighQuality;
            int x = (lado - pl) / 2, y = (lado - pa) / 2;
            g.FillRectangle(Brushes.White, x, y, pl, pa);
            g.DrawImage(im, x, y, pl, pa);
            g.DrawRectangle(borda, x + borda.Width / 2, y + borda.Width / 2, pl - borda.Width, pa - borda.Width); // por dentro da página
            // o cachorro passa um pouco do canto de baixo da página, à direita
            float c = lado * Cachorro;
            g.DrawImage(cao, Math.Min(x + pl - c * 0.72f, lado - c), lado - c - Math.Max(0, y - lado * 0.05f), c, c);
            var png = new MemoryStream();
            b.Save(png, ImageFormat.Png);
            return png.ToArray();
        }
    }
}
