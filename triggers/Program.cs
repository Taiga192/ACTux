using System;
using System.Collections.Generic;
using System.Threading;
using System.Windows.Forms;

namespace Triggers
{
    static class Program
    {
        const string Usage = "usage: actux-triggers.exe --plugin <Triggernometry.dll> --config <folder> --log <file> [--overlay <ws url>] [--port <port>] [--editor]";

        static readonly TimeSpan HostGoneLimit = TimeSpan.FromSeconds(90);

        [STAThread]
        static int Main(string[] args)
        {
            var options = Parse(args);
            if (!options.ContainsKey("plugin") || !options.ContainsKey("config") || !options.ContainsKey("log"))
            {
                Console.Error.WriteLine(Usage);
                return 2;
            }

            using (var instance = new Mutex(true, "ACTux.Triggers", out var first))
            {
                if (!first)
                {
                    Console.Error.WriteLine("already running");
                    return 1;
                }
                Log.Open(options["log"]);
                return Run(options);
            }
        }

        static int Run(Dictionary<string, string> options)
        {
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            Application.ThreadException += (sender, e) => Log.Write("ui error: " + e.Exception);
            AppDomain.CurrentDomain.UnhandledException += (sender, e) => Log.Write("fatal: " + e.ExceptionObject);

            var overlay = new Overlay(new Uri(options.TryGetValue("overlay", out var address) ? address : "ws://127.0.0.1:10601/ws"));
            var engine = new Engine(options["plugin"], options["config"], overlay);
            var commands = new Commands(engine, options.TryGetValue("port", out var port) ? int.Parse(port) : 10612);
            var context = new ApplicationContext();
            commands.QuitRequested += context.ExitThread;

            try
            {
                engine.Load();
            }
            catch (Exception e)
            {
                Log.Write("Triggernometry could not be loaded: " + e);
                return 3;
            }

            engine.Window.BeginInvoke(new Action(() =>
            {
                try
                {
                    engine.Start();
                    overlay.Start();
                    commands.Start();
                    if (options.ContainsKey("editor"))
                        engine.ShowEditor();
                }
                catch (Exception e)
                {
                    Log.Write("Triggernometry could not be started: " + e);
                    context.ExitThread();
                }
            }));

            var watchdog = new System.Windows.Forms.Timer { Interval = 5000 };
            watchdog.Tick += (sender, e) =>
            {
                if (!overlay.IsConnected && DateTime.Now - overlay.LastConnected > HostGoneLimit && !engine.Window.Visible)
                {
                    Log.Write("ACTux is gone, stopping");
                    context.ExitThread();
                }
            };
            watchdog.Start();

            Application.Run(context);
            watchdog.Stop();
            engine.Stop();
            Log.Write("stopped");
            return 0;
        }

        static Dictionary<string, string> Parse(string[] args)
        {
            var options = new Dictionary<string, string>();
            for (var i = 0; i < args.Length; i++)
            {
                if (!args[i].StartsWith("--"))
                    continue;
                var name = args[i].Substring(2);
                var hasValue = i + 1 < args.Length && !args[i + 1].StartsWith("--");
                options[name] = hasValue ? args[++i] : "";
            }
            return options;
        }
    }
}
