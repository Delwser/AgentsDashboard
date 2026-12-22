// AgentsDashboard.exe: opens the included Python without a console window. Compiled by installer/construir.py.
using System;
using System.Diagnostics;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;

static class Iniciador
{
    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    static extern int MessageBoxW(IntPtr dono, string texto, string titulo, uint tipo);

    [DllImport("user32.dll")]
    static extern bool AllowSetForegroundWindow(int pid);

    static int Main(string[] args)
    {
        string raiz = AppDomain.CurrentDomain.BaseDirectory;
        string python = Path.Combine(raiz, "python", "pythonw.exe");
        string programa = Path.Combine(raiz, "desktop", "programa.py");
        foreach (string arquivo in new[] { python, programa })
            if (!File.Exists(arquivo))
                return Falhou(args, "Falta um arquivo do programa:\n" + arquivo + "\n\nInstale o Agents Dashboard de novo.");

        // -I: nothing from the person's own Python or folders gets in
        var linha = new StringBuilder("-I " + Aspas(programa));
        foreach (string a in args) linha.Append(' ').Append(Aspas(a));
        try
        {
            var p = Process.Start(new ProcessStartInfo(python, linha.ToString())
            {
                UseShellExecute = false,
                // not the program's folder: whatever keeps running would stop it from being removed
                WorkingDirectory = Environment.GetFolderPath(Environment.SpecialFolder.UserProfile)
            });
            AllowSetForegroundWindow(p.Id);
            if (!DoInstalador(args)) return 0;
            p.WaitForExit();
            return p.ExitCode;
        }
        catch (Exception e)
        {
            return Falhou(args, "O Agents Dashboard não abriu.\n\n" + e.Message);
        }
    }

    // The installer waits for these two and does the talking itself: a box here would leave it stuck.
    static bool DoInstalador(string[] args)
    {
        foreach (string a in args)
        {
            // what comes after a link is not ours (programa.py ignores it too)
            if (a.StartsWith("agentsdashboard:", StringComparison.OrdinalIgnoreCase)) return false;
            if (a == "--sair" || a == "--apagar-dados") return true;
        }
        return false;
    }

    static int Falhou(string[] args, string texto)
    {
        if (Array.IndexOf(args, "--sem-janela") < 0 && !DoInstalador(args)) MessageBoxW(IntPtr.Zero, texto, "Agents Dashboard", 0x10010);
        return 2;
    }

    // Quoting rules of Windows: a backslash only counts as an escape before a quote.
    static string Aspas(string s)
    {
        var b = new StringBuilder("\"");
        int barras = 0;
        foreach (char c in s)
        {
            if (c == '\\') { barras++; continue; }
            b.Append('\\', c == '"' ? barras * 2 + 1 : barras).Append(c);
            barras = 0;
        }
        return b.Append('\\', barras * 2).Append('"').ToString();
    }
}
