using System;
using System.Diagnostics;
using System.IO;
using System.Windows.Forms;

internal static class Launcher
{
    [STAThread]
    private static int Main()
    {
        string root = AppContext.BaseDirectory.TrimEnd(Path.DirectorySeparatorChar);
        string python = Path.Combine(root, "runtime\\Scripts\\pythonw.exe");
        string logDir = Path.Combine(root, "logs");
        string logPath = Path.Combine(logDir, "launcher.log");

        try
        {
            Directory.CreateDirectory(logDir);
            if (!File.Exists(python))
            {
                throw new FileNotFoundException(
                    "Thiếu Python runtime. Hãy chạy lại TrungVietViDep-Setup.exe để sửa cài đặt.",
                    python
                );
            }

            var startInfo = new ProcessStartInfo
            {
                FileName = python,
                Arguments = "-m ai_dubbing_worker.gui",
                WorkingDirectory = root,
                UseShellExecute = false,
                CreateNoWindow = true,
            };
            startInfo.EnvironmentVariables["PYTHONPATH"] = Path.Combine(root, "backend", "src");
            startInfo.EnvironmentVariables["AI_DUBBING_PROJECT_ROOT"] = root;
            startInfo.EnvironmentVariables["AI_DUBBING_GUI"] = "qt";
            Process.Start(startInfo);
            return 0;
        }
        catch (Exception error)
        {
            try
            {
                File.AppendAllText(logPath, DateTime.Now.ToString("O") + " " + error + Environment.NewLine);
            }
            catch
            {
                // The message box below remains the final fallback.
            }
            MessageBox.Show(
                error.Message + Environment.NewLine + Environment.NewLine + "Log: " + logPath,
                "Trung Việt ViDep",
                MessageBoxButtons.OK,
                MessageBoxIcon.Error
            );
            return 1;
        }
    }
}
