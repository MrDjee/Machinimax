// Machinimax.exe : lance le logiciel (outils\python\pythonw.exe logiciel\atelier.py), sans fenetre noire.
// Compile par fabriquer.py avec le compilateur C# fourni avec Windows (csc.exe). Rien d'autre ici : tout le logiciel est
// dans le dossier "logiciel", lisible et modifiable.
using System;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Runtime.InteropServices;

static class Lanceur
{
    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    static extern int MessageBox(IntPtr parent, string texte, string titre, uint genre);

    [STAThread]
    static int Main()
    {
        string ici = AppDomain.CurrentDomain.BaseDirectory;
        string python = Path.Combine(ici, "outils", "python", "pythonw.exe");
        string atelier = Path.Combine(ici, "logiciel", "atelier.py");
        bool francais = CultureInfo.CurrentUICulture.TwoLetterISOLanguageName == "fr";
        if (!File.Exists(python) || !File.Exists(atelier))
        {
            // Cas courant : double-clic dans l'archive .zip, Windows n'en extrait que ce fichier.
            MessageBox(IntPtr.Zero, francais
                ? "Des fichiers manquent à côté de Machinimax.exe.\n\nExtrais d'abord toute l'archive dans un dossier (clic droit, « Extraire tout »), puis ouvre Machinimax.exe dans ce dossier."
                : "Files are missing next to Machinimax.exe.\n\nFirst extract the whole archive to a folder (right-click, \"Extract All\"), then open Machinimax.exe in that folder.",
                "Machinimax", 0x30);
            return 1;
        }
        try
        {
            ProcessStartInfo p = new ProcessStartInfo(python, "-I \"" + atelier + "\"");
            p.WorkingDirectory = Path.Combine(ici, "logiciel");
            p.UseShellExecute = false;
            Process.Start(p);
            return 0;
        }
        catch (Exception e)
        {
            MessageBox(IntPtr.Zero, (francais ? "Machinimax n'a pas pu démarrer.\n\n" : "Machinimax could not start.\n\n") + e.Message, "Machinimax", 0x10);
            return 1;
        }
    }
}
