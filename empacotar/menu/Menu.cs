// CarameloMenu.exe: o que o botão direito do Explorador chama para juntar arquivos.
// O Windows abre o programa do item uma vez para cada arquivo escolhido, e abrir o Caramelo leva segundos em alguns
// computadores. Este abre na hora: cada um deixa o seu arquivo anotado em uma pasta da pessoa, e o primeiro espera pararem
// de chegar outros e abre o Caramelo uma vez só, com a lista. Compilado por gerar.py, com o .NET que já vem no Windows.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Threading;

[assembly: AssemblyTitle("Caramelo")]
[assembly: AssemblyProduct("Caramelo")]

static class Menu
{
    const int Calma = 600;           // milissegundos sem chegar outro arquivo
    const double Velho = 5;          // minutos: sobra de uma vez que não terminou não entra na lista de agora

    [DllImport("user32.dll")] static extern bool AllowSetForegroundWindow(int processo);

    // Os nomes vão como o Windows os guarda: ele aceita metade de um caractere, que uma conversão para texto trocaria.
    static byte[] Bytes(string s) { var b = new byte[s.Length * 2]; Buffer.BlockCopy(s.ToCharArray(), 0, b, 0, b.Length); return b; }
    static string Texto(byte[] b) { var c = new char[b.Length / 2]; Buffer.BlockCopy(b, 0, c, 0, c.Length * 2); return new string(c); }

    static int Main(string[] args)
    {
        if (args.Length != 3 || args[0] != "--fazer") return 2;
        // fica em _internal, que a atualização troca inteira junto com o programa
        string programa = Path.GetFullPath(Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "..\\Caramelo.exe"));
        // o Explorador abre este na pasta dos arquivos, que assim ficaria presa
        Environment.CurrentDirectory = Environment.SystemDirectory;
        try { return Juntar(programa, args[1], args[2]); }
        catch (Exception)  // sem pasta temporária ou sem espaço: cada arquivo vai direto, e o Caramelo os reúne, mais devagar
        {
            return Abrir(programa, "--fazer " + args[1] + " \"" + args[2] + "\"") ? 0 : 1;
        }
    }

    static int Juntar(string programa, string acao, string arquivo)
    {
        foreach (char c in acao) if (c < 'a' || c > 'z') return 2;
        string pasta = Path.Combine(Path.GetTempPath(), "CarameloMenu");
        Directory.CreateDirectory(pasta);
        string meu = Path.Combine(pasta, acao + "-" + Guid.NewGuid().ToString("N"));
        File.WriteAllBytes(meu + ".novo", Bytes(arquivo));
        File.Move(meu + ".novo", meu + ".pedido");  // só aparece para os outros depois de inteiro
        using (var vez = new Mutex(false, "Local\\CarameloMenu-" + acao))
        {
            try { vez.WaitOne(); } catch (AbandonedMutexException) { }  // o anterior foi encerrado: a vez é deste
            try
            {
                if (!File.Exists(meu + ".pedido")) return 0;  // já foi na lista de outro
                string[] lista = Esperar(pasta, acao);
                var nomes = new List<string>();
                foreach (string f in lista)
                {
                    bool velho = (DateTime.UtcNow - File.GetLastWriteTimeUtc(f)).TotalMinutes > Velho;
                    if (!velho || f == meu + ".pedido") nomes.Add(Texto(File.ReadAllBytes(f)));
                }
                string saida = Path.Combine(pasta, "lista-" + Guid.NewGuid().ToString("N") + ".txt");
                File.WriteAllBytes(saida, Bytes(string.Join("\n", nomes.ToArray())));
                if (!Abrir(programa, "--fazer " + acao + " --lista \"" + saida + "\"")) { File.Delete(saida); return 1; }
                foreach (string f in lista) File.Delete(f);
                foreach (string f in Directory.GetFiles(pasta, "lista-*.txt"))  // o Caramelo apaga a sua ao ler; esta ficou de uma vez em que ele não abriu
                    if ((DateTime.UtcNow - File.GetLastWriteTimeUtc(f)).TotalMinutes > Velho) File.Delete(f);
                return 0;
            }
            finally { vez.ReleaseMutex(); }
        }
    }

    static string[] Esperar(string pasta, string acao)
    {
        string[] lista = Directory.GetFiles(pasta, acao + "-*.pedido");
        for (int parado = 0; parado < Calma; parado += 50)
        {
            Thread.Sleep(50);
            string[] agora = Directory.GetFiles(pasta, acao + "-*.pedido");
            if (agora.Length != lista.Length) parado = 0;
            lista = agora;
        }
        return lista;
    }

    static bool Abrir(string programa, string args)
    {
        try
        {
            using (Process p = Process.Start(new ProcessStartInfo(programa, args) { UseShellExecute = false, WorkingDirectory = Path.GetDirectoryName(programa) }))
                AllowSetForegroundWindow(p.Id);  // quem recebeu o clique foi este
            return true;
        }
        catch (System.ComponentModel.Win32Exception) { return false; }  // o Caramelo não está lá, ou foi impedido de abrir
    }
}
