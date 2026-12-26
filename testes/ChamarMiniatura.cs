// Para test_miniaturas.py: chama o componente pelas interfaces do Windows, como o Explorador, sem registrar nada.
using System;
using System.Drawing;
using System.Drawing.Imaging;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Runtime.InteropServices.ComTypes;

static class Chamar
{
    [DllImport("shlwapi.dll", CharSet = CharSet.Unicode, PreserveSig = false)]
    static extern void SHCreateStreamOnFileEx(string arquivo, uint modo, uint atributos, bool criar, IStream molde, out IStream fluxo);
    [DllImport("gdi32.dll")]
    static extern int GetObject(IntPtr h, int n, byte[] b);
    [UnmanagedFunctionPointer(CallingConvention.StdCall)]
    delegate int Iniciar(IntPtr eu, IntPtr fluxo, uint modo);
    [UnmanagedFunctionPointer(CallingConvention.StdCall)]
    delegate int Obter(IntPtr eu, uint lado, out IntPtr imagem, out uint transparencia);

    static T Metodo<T>(IntPtr eu) where T : class
    {
        IntPtr tabela = Marshal.ReadIntPtr(eu);
        return (T)(object)Marshal.GetDelegateForFunctionPointer(Marshal.ReadIntPtr(tabela, 3 * IntPtr.Size), typeof(T));
    }

    static IntPtr Interface(object o, string id)
    {
        Guid g = new Guid(id);
        IntPtr base_ = Marshal.GetIUnknownForObject(o), p;
        Marshal.ThrowExceptionForHR(Marshal.QueryInterface(base_, ref g, out p));
        return p;
    }

    [STAThread]
    static int Main(string[] a)
    {
        object o = Activator.CreateInstance(Assembly.LoadFrom(a[0]).GetType("Miniatura"));
        IStream f;
        SHCreateStreamOnFileEx(a[1], 0x40, 0, false, null, out f);
        IntPtr ini = Interface(o, "b824b49d-22ac-4161-ac8a-9916e8fa3f7f"), obt = Interface(o, "e357fccd-a995-4576-b01f-234630154e96");
        Metodo<Iniciar>(ini)(ini, Marshal.GetComInterfaceForObject(f, typeof(IStream)), 0);
        IntPtr h;
        uint t;
        int r = Metodo<Obter>(obt)(obt, uint.Parse(a[2]), out h, out t);
        if (r != 0)
        {
            Console.WriteLine("erro 0x{0:X8}", r);
            return h == IntPtr.Zero ? 3 : 4;
        }
        var d = new byte[104]; // DIBSECTION: largura, altura, bytes por linha e, no 24, os pontos
        GetObject(h, d.Length, d);
        int l = BitConverter.ToInt32(d, 4), al = BitConverter.ToInt32(d, 8);
        using (var b = new Bitmap(l, al, l * 4, PixelFormat.Format32bppPArgb, new IntPtr(BitConverter.ToInt64(d, 24))))
            b.Save(a[3], ImageFormat.Png);
        Console.WriteLine("transparencia {0}", t);
        return 0;
    }
}
