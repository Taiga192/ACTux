using System;
using System.Collections;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Runtime.CompilerServices;
using System.Runtime.InteropServices;
using System.Text;
using System.Windows.Forms;

namespace Triggers
{
    public class Engine
    {
        static readonly (string Hook, string Method)[] Hooks =
        {
            ("InCombatHook", nameof(InCombat)),
            ("SetCombatStateHook", nameof(SetCombatState)),
            ("UseDeucalionHook", nameof(IgnoreFlag)),
            ("LogAllNetworkHook", nameof(IgnoreFlag)),
            ("CurrentZoneHook", nameof(CurrentZone)),
            ("ActiveEncounterHook", nameof(NoText)),
            ("LastEncounterHook", nameof(NoText)),
            ("EncounterDurationHook", nameof(EncounterDuration)),
            ("TtsPlaybackHook", nameof(Say)),
            ("SoundPlaybackHook", nameof(PlaySound)),
            ("CustomTriggerCheckHook", nameof(No)),
            ("CustomTriggerHook", nameof(NoCustomTriggers)),
            ("CornerShowHook", nameof(Nothing)),
            ("CornerHideHook", nameof(Nothing)),
            ("TabLocateHook", nameof(LocateTab)),
            ("CheckUpdateHook", nameof(Nothing)),
            ("ActInitedHook", nameof(Yes)),
            ("ACTEncounterLogHook", nameof(IgnoreText)),
        };

        readonly Overlay overlay;
        readonly GamePlugin game;
        readonly string pluginFile;
        readonly string configFolder;

        Type pluginType;
        Action<bool, string, string> beforeLogLine;
        Action<bool, string, string> onLogLine;
        Action<string[]> combatEvent;
        string zone = "";
        bool inCombat;
        double duration;

        public Form Window { get; private set; }
        public object Plugin { get; private set; }
        public string Version { get; private set; } = "";
        public bool Ready { get; private set; }
        public string Zone => zone;
        public bool Connected => overlay.IsConnected;

        public object Interface => Reflect.Get(Plugin, "ui");
        public object Configuration => Reflect.Get(Plugin, "cfg");

        public Engine(string pluginFile, string configFolder, Overlay overlay)
        {
            this.pluginFile = pluginFile;
            this.configFolder = configFolder;
            this.overlay = overlay;
            game = new GamePlugin(overlay);
        }

        public void Load()
        {
            var proxy = Assembly.LoadFrom(pluginFile);
            RuntimeHelpers.RunModuleConstructor(proxy.ManifestModule.ModuleHandle);
            var engine = Assembly.Load("TriggernometryPlugin");
            Version = engine.GetName().Version.ToString();
            pluginType = engine.GetType("Triggernometry.RealPlugin", true);
            Log.Write($"Triggernometry {Version}");

            Reflect.CallStatic(pluginType, "ResetPlugin");
            Plugin = Reflect.GetStatic(pluginType, "plug");

            Window = new Form
            {
                Text = "Triggernometry",
                Width = 1280,
                Height = 820,
                StartPosition = FormStartPosition.CenterScreen,
                ShowInTaskbar = true,
            };
            Window.FormClosing += (sender, e) =>
            {
                if (e.CloseReason != CloseReason.UserClosing)
                    return;
                e.Cancel = true;
                Window.Hide();
                Save();
            };
            var handle = Window.Handle;

            Reflect.Set(Plugin, "mainform", Window);
            Reflect.Set(Plugin, "path", configFolder);
            Reflect.Set(Plugin, "pluginPath", Path.GetDirectoryName(pluginFile));
            Reflect.Set(Plugin, "pluginName", Path.GetFileName(pluginFile));
            WireHooks();

            beforeLogLine = (Action<bool, string, string>)Delegate.CreateDelegate(typeof(Action<bool, string, string>), Plugin, "BeforeLogLineRead");
            onLogLine = (Action<bool, string, string>)Delegate.CreateDelegate(typeof(Action<bool, string, string>), Plugin, "OnLogLineRead");
            combatEvent = (Action<string[]>)Delegate.CreateDelegate(typeof(Action<string[]>), Plugin, "ExtendedACTEvents");
        }

        public void Start()
        {
            var tabs = new TabControl { Dock = DockStyle.Fill };
            var page = new TabPage("Triggernometry");
            tabs.TabPages.Add(page);
            var status = new Label { Dock = DockStyle.Bottom, Height = 18 };
            Window.Controls.Add(tabs);
            Window.Controls.Add(status);

            Reflect.Call(Plugin, "InitPlugin", page, status);
            if (!string.IsNullOrWhiteSpace(status.Text))
                Log.Write("status: " + status.Text.Split('\n')[0]);
            Settle();

            overlay.Received += Receive;
            game.Start();
            Ready = true;
            Log.Write("engine running");
        }

        public void Stop()
        {
            if (!Ready)
                return;
            Ready = false;
            try
            {
                Save();
                Reflect.Call(Plugin, "DeInitPlugin");
            }
            catch (Exception e)
            {
                Log.Write("shutdown: " + e.Message);
            }
        }

        public void Save()
        {
            Reflect.Call(Plugin, "SaveCurrentConfig");
        }

        public void ShowEditor()
        {
            if (Window.InvokeRequired)
            {
                Window.BeginInvoke(new Action(ShowEditor));
                return;
            }
            if (Window.WindowState == FormWindowState.Minimized)
                Window.WindowState = FormWindowState.Normal;
            Window.Show();
            Window.Activate();
        }

        void Settle()
        {
            var config = Configuration;
            Reflect.Set(config, "ShowWelcome", false);
            Reflect.Set(config, "UpdateNotifications", "No");
            Reflect.Set(config, "DefaultRepository", "No");
            Reflect.Set(config, "TtsMethod", "ACT");
            Reflect.Set(config, "SoundMethod", "ACT");
            var ui = Interface;
            if (ui != null)
            {
                Reflect.Call(Reflect.Get(ui, "Toasts"), "Clear");
                if (Reflect.Get(ui, "pnlToastSpace") is Control toasts)
                {
                    foreach (var toast in toasts.Controls.Cast<Control>().ToList())
                    {
                        toasts.Controls.Remove(toast);
                        toast.Dispose();
                    }
                    toasts.Visible = false;
                }
                foreach (var name in new[] { "pnlWelcome", "pnlUi" })
                {
                    if (Reflect.Get(ui, name) is Control panel)
                        panel.Visible = name == "pnlUi";
                }
                if (Reflect.Get(ui, "btnOptions") is ToolStripItem options)
                    options.Enabled = true;
            }
            Save();
        }

        void WireHooks()
        {
            foreach (var (hook, method) in Hooks)
            {
                if (!Reflect.Has(pluginType, hook))
                {
                    Log.Write("hook not offered by this version: " + hook);
                    continue;
                }
                Reflect.Set(Plugin, hook, Reflect.Adapt(Reflect.MemberType(pluginType, hook), this, method));
            }
            Reflect.SetStatic(pluginType, "InstanceHook", Reflect.Adapt(Reflect.MemberType(pluginType, "InstanceHook"), this, nameof(GameInstance)));
        }

        void Receive(Dictionary<string, object> message)
        {
            if (!Ready)
                return;
            switch (message.Text("type"))
            {
                case "LogLine":
                    LogLine(message);
                    break;
                case "ChangeZone":
                    zone = message.Text("zoneName") ?? "";
                    game.DataSubscription.RaiseZoneChanged((uint)message.Number("zoneID"), zone);
                    break;
                case "ChangePrimaryPlayer":
                    game.PrimaryPlayer(message);
                    break;
                case "InCombat":
                    var combat = message.Flag("inACTCombat");
                    if (combat != inCombat)
                    {
                        inCombat = combat;
                        combatEvent(new[] { combat ? "OnCombatStart" : "OnCombatEnd" });
                    }
                    break;
                case "CombatData":
                    duration = message.Child("Encounter").Number("DURATION");
                    break;
            }
        }

        void LogLine(Dictionary<string, object> message)
        {
            var raw = message.Text("rawLine");
            var fields = message.List("line");
            if (raw == null || fields == null)
                return;
            var parts = new string[fields.Count];
            for (var i = 0; i < parts.Length; i++)
                parts[i] = fields[i] as string ?? "";
            if (parts.Length > 3 && parts[0] == "01")
                zone = parts[3];
            beforeLogLine(false, raw, zone);
            var actLine = ActLine.From(parts);
            if (actLine != null)
                onLogLine(false, actLine, zone);
        }

        public bool InCombat() => inCombat;

        public void SetCombatState(bool combat)
        {
            if (!combat)
                overlay.Send(new Dictionary<string, object> { ["call"] = "endEncounter" });
        }

        public void IgnoreFlag(bool value)
        {
        }

        public void IgnoreText(string value)
        {
        }

        public string CurrentZone() => zone;

        public string NoText() => "";

        public double EncounterDuration() => duration;

        public void Say(string text)
        {
            if (!string.IsNullOrWhiteSpace(text))
                overlay.Send(new Dictionary<string, object> { ["call"] = "say", ["text"] = text });
        }

        public void PlaySound(string file, int volume)
        {
            var path = UnixPath(file);
            if (path != null)
                overlay.Send(new Dictionary<string, object> { ["call"] = "playSound", ["file"] = path });
        }

        public bool No() => false;

        public bool Yes() => true;

        public object NoCustomTriggers() => null;

        public void Nothing()
        {
        }

        public void LocateTab(object page) => ShowEditor();

        public object GameInstance(string fileName, string typeName)
        {
            var wrapper = Activator.CreateInstance(pluginType.GetNestedType("PluginWrapper"));
            Reflect.Set(wrapper, "pluginObj", game);
            Reflect.Set(wrapper, "state", 1);
            return wrapper;
        }

        [DllImport("kernel32.dll", CharSet = CharSet.Unicode, CallingConvention = CallingConvention.Cdecl)]
        static extern IntPtr wine_get_unix_file_name(string dosPath);

        [DllImport("kernel32.dll")]
        static extern IntPtr GetProcessHeap();

        [DllImport("kernel32.dll")]
        static extern bool HeapFree(IntPtr heap, uint flags, IntPtr memory);

        static string UnixPath(string file)
        {
            if (string.IsNullOrWhiteSpace(file))
                return null;
            if (file.StartsWith("http://") || file.StartsWith("https://"))
                return file;
            try
            {
                var full = Path.GetFullPath(file);
                var pointer = wine_get_unix_file_name(full);
                if (pointer == IntPtr.Zero)
                    return null;
                var bytes = new List<byte>();
                for (var offset = 0; ; offset++)
                {
                    var value = Marshal.ReadByte(pointer, offset);
                    if (value == 0)
                        break;
                    bytes.Add(value);
                }
                HeapFree(GetProcessHeap(), 0, pointer);
                return Encoding.UTF8.GetString(bytes.ToArray());
            }
            catch (Exception e)
            {
                Log.Write("sound path not usable: " + file + " (" + e.Message + ")");
                return null;
            }
        }
    }
}
