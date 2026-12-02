using System;
using System.Diagnostics;
using System.IO;
using System.Windows.Forms;

class Launcher {
    [STAThread]
    static void Main() {
        var root = AppDomain.CurrentDomain.BaseDirectory;
        try {
            var child = new ProcessStartInfo(Path.Combine(root, @"runtime\pythonw.exe"),
                                             "-I -B boot.py");
            child.WorkingDirectory = root;
            child.UseShellExecute = false;
            child.EnvironmentVariables["PATH"] = Path.Combine(root,"tools") + ";" + Environment.GetEnvironmentVariable("PATH");
            Process.Start(child);
        } catch (Exception e) { MessageBox.Show(e.Message,"TabForge"); }
    }
}
