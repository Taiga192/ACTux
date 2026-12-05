using System;
using System.Collections;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Net;
using System.Net.Sockets;
using System.Reflection;
using System.Text;
using System.Threading;
using System.Windows.Forms;

namespace Triggers
{
    class Commands
    {
        const int RepositoryIcon = 3;
        const int UnavailableRepositoryIcon = 4;
        const int ReadmeIcon = 7;

        readonly Engine engine;
        readonly int port;

        public event Action QuitRequested;

        public Commands(Engine engine, int port)
        {
            this.engine = engine;
            this.port = port;
        }

        object Interface => engine.Interface;

        TreeView Tree => (TreeView)Reflect.Get(Interface, "treeView1");

        TreeNode LocalRoot => Tree.Nodes[0];

        TreeNode RemoteRoot => Tree.Nodes[1];

        public void Start()
        {
            var listener = new TcpListener(IPAddress.Loopback, port);
            listener.Start();
            Log.Write($"commands on 127.0.0.1:{port}");
            new Thread(() => Accept(listener)) { IsBackground = true, Name = "commands" }.Start();
        }

        void Accept(TcpListener listener)
        {
            while (true)
            {
                var client = listener.AcceptTcpClient();
                new Thread(() => Serve(client)) { IsBackground = true, Name = "command" }.Start();
            }
        }

        void Serve(TcpClient client)
        {
            using (client)
            using (var stream = client.GetStream())
            using (var reader = new StreamReader(stream, new UTF8Encoding(false)))
            using (var writer = new StreamWriter(stream, new UTF8Encoding(false)))
            {
                object reply;
                try
                {
                    var request = Json.Read(reader.ReadLine() ?? "");
                    reply = engine.Window.Invoke(new Func<object>(() => Handle(request)));
                }
                catch (Exception e)
                {
                    reply = new Dictionary<string, object> { ["error"] = Reason(e) };
                }
                writer.WriteLine(Json.Write(reply ?? new Dictionary<string, object>()));
                writer.Flush();
            }
        }

        static string Reason(Exception e)
        {
            while (e is TargetInvocationException && e.InnerException != null)
                e = e.InnerException;
            return e.Message;
        }

        object Handle(Dictionary<string, object> request)
        {
            if (!engine.Ready)
                throw new InvalidOperationException("Triggernometry is still starting");
            var command = request.Text("command");
            switch (command)
            {
                case "status":
                    return Status();
                case "tree":
                    return new Dictionary<string, object> { ["nodes"] = new[] { Describe(LocalRoot, true), Describe(RemoteRoot, true) } };
                case "enable":
                    return SetEnabled(Find(request.Text("node")), request.Flag("enabled"));
                case "remove":
                    return Remove(Find(request.Text("node")));
                case "fire":
                    return Fire(Find(request.Text("node")));
                case "update":
                    return Update(request.Text("node") is string node ? Find(node) : RemoteRoot);
                case "import":
                    return Import(request.Text("xml"));
                case "add":
                    return AddRepository(request.Text("name"), request.Text("address"));
                case "log":
                    return new Dictionary<string, object> { ["lines"] = LogLines((int)request.Number("count")) };
                case "editor":
                    engine.ShowEditor();
                    return Done();
                case "quit":
                    QuitRequested?.Invoke();
                    return Done();
                default:
                    throw new ArgumentException("unknown command " + command);
            }
        }

        static Dictionary<string, object> Done()
        {
            return new Dictionary<string, object> { ["ok"] = true };
        }

        Dictionary<string, object> Status()
        {
            int triggers = 0, active = 0;
            Count(LocalRoot, true, ref triggers, ref active);
            Count(RemoteRoot, true, ref triggers, ref active);
            return new Dictionary<string, object>
            {
                ["version"] = engine.Version,
                ["connected"] = engine.Connected,
                ["zone"] = engine.Zone,
                ["editor"] = engine.Window.Visible,
                ["triggers"] = triggers,
                ["active"] = active,
                ["repositories"] = RemoteRoot.Nodes.Count,
            };
        }

        static void Count(TreeNode node, bool parentActive, ref int triggers, ref int active)
        {
            var isActive = parentActive && node.Checked;
            if (Kind(node) == "trigger")
            {
                triggers++;
                if (isActive)
                    active++;
            }
            foreach (TreeNode child in node.Nodes)
                Count(child, isActive, ref triggers, ref active);
        }

        static string Kind(TreeNode node)
        {
            if (node.ImageIndex == ReadmeIcon)
                return "readme";
            switch (node.Tag?.GetType().Name)
            {
                case "Trigger":
                    return "trigger";
                case "Folder":
                    return "folder";
                case "Repository":
                    return "repository";
                case "RepositoryFolder":
                    return "repositories";
                default:
                    return "other";
            }
        }

        static string Key(TreeNode node)
        {
            var tag = node.Tag;
            if (tag != null && Reflect.Has(tag.GetType(), "Id"))
                return Reflect.Get(tag, "Id").ToString();
            return Kind(node) + node.Index;
        }

        static string Id(TreeNode node)
        {
            return node.Parent == null ? Key(node) : Id(node.Parent) + "/" + Key(node);
        }

        TreeNode Find(string id)
        {
            if (string.IsNullOrEmpty(id))
                throw new ArgumentException("no node given");
            var keys = id.Split('/');
            var nodes = Tree.Nodes;
            TreeNode found = null;
            foreach (var key in keys)
            {
                found = nodes.Cast<TreeNode>().FirstOrDefault(n => Key(n) == key);
                if (found == null)
                    throw new ArgumentException("this entry no longer exists");
                nodes = found.Nodes;
            }
            return found;
        }

        Dictionary<string, object> Describe(TreeNode node, bool parentActive)
        {
            var active = parentActive && node.Checked;
            var kind = Kind(node);
            var description = new Dictionary<string, object>
            {
                ["id"] = Id(node),
                ["name"] = node.Text,
                ["kind"] = kind,
                ["enabled"] = node.Checked,
                ["active"] = active,
                ["remote"] = IsRemote(node),
            };
            if (kind == "repository")
            {
                description["address"] = Reflect.Get(node.Tag, "Address") as string ?? "";
                var checkedAt = (DateTime)Reflect.Get(node.Tag, "LastUpdatedTrig");
                description["checked"] = checkedAt.Year > 2000 ? checkedAt.ToString("yyyy-MM-dd HH:mm") : "";
                description["available"] = node.ImageIndex != UnavailableRepositoryIcon;
            }
            if (node.Nodes.Count > 0)
                description["children"] = node.Nodes.Cast<TreeNode>().Select(child => Describe(child, active)).ToArray();
            return description;
        }

        bool IsRemote(TreeNode node)
        {
            for (var current = node; current != null; current = current.Parent)
            {
                if (current == RemoteRoot)
                    return true;
            }
            return false;
        }

        object SetEnabled(TreeNode node, bool enabled)
        {
            if (node.Checked != enabled)
            {
                var noticed = false;
                TreeViewEventHandler watch = (sender, e) => noticed |= e.Node == node;
                Tree.AfterCheck += watch;
                node.Checked = enabled;
                Tree.AfterCheck -= watch;
                if (!noticed)
                    Reflect.Call(Interface, "treeView1_AfterCheck", Tree, new TreeViewEventArgs(node, TreeViewAction.ByMouse));
                engine.Save();
            }
            return Done();
        }

        object Remove(TreeNode node)
        {
            var kind = Kind(node);
            if (node.Parent == null || kind == "readme")
                throw new InvalidOperationException("this entry cannot be removed");
            if (kind != "repository" && IsRemote(node))
                throw new InvalidOperationException("entries inside a repository can only be turned off");
            var tag = node.Tag;
            node.Parent.Nodes.Remove(node);
            switch (kind)
            {
                case "trigger":
                    Reflect.Call(Reflect.Get(Reflect.Get(tag, "Parent"), "Triggers"), "Remove", tag);
                    Reflect.Call(engine.Plugin, "RemoveTrigger", tag);
                    break;
                case "folder":
                    Reflect.Call(Reflect.Get(Reflect.Get(tag, "Parent"), "Folders"), "Remove", tag);
                    Reflect.Call(Interface, "RemoveAllTriggers", tag);
                    break;
                case "repository":
                    Reflect.Call(Reflect.Get(Reflect.Get(tag, "Parent"), "Repositories"), "Remove", tag);
                    Reflect.Call(Interface, "RemoveAllTriggers", Reflect.Get(tag, "Root"));
                    break;
                default:
                    throw new InvalidOperationException("this entry cannot be removed");
            }
            engine.Save();
            return Done();
        }

        object Fire(TreeNode node)
        {
            if (Kind(node) != "trigger")
                throw new InvalidOperationException("only triggers can be fired");
            var forceType = engine.Plugin.GetType().Assembly.GetType("Triggernometry.Action+TriggerForceTypeEnum", true);
            Reflect.Call(Interface, "ForceFireTrigger", node.Tag, Reflect.Enum(forceType, "SkipAll"));
            return Done();
        }

        object Update(TreeNode node)
        {
            var kind = Kind(node);
            if (kind != "repository" && kind != "repositories")
                throw new InvalidOperationException("only repositories can be updated");
            Reflect.Call(Interface, "ForceUpdateRepository", node);
            return Done();
        }

        object Import(string xml)
        {
            if (string.IsNullOrWhiteSpace(xml))
                throw new ArgumentException("nothing to import");
            var formType = engine.Plugin.GetType().Assembly.GetType("Triggernometry.Forms.ImportForm", true);
            using (var form = (Form)Activator.CreateInstance(formType, engine.Plugin))
            {
                Reflect.Set(form, "importData", xml);
                Reflect.Set(form, "importMethod", 1);
                Reflect.Call(form, "TryImportText");
                var imported = (TreeView)Reflect.Get(form, "treeView1");
                if (imported.Nodes.Count == 0)
                    throw new InvalidOperationException("the text contained no triggers");
                var name = imported.Nodes[0].Text;
                Tree.SelectedNode = LocalRoot;
                Reflect.Call(Interface, "ImportResultsFromForm", form);
                var warning = Reflect.Get(form, "lblWarning") is Label label ? label.Text : "";
                engine.Save();
                return new Dictionary<string, object> { ["name"] = name, ["warning"] = warning };
            }
        }

        object AddRepository(string name, string address)
        {
            if (string.IsNullOrWhiteSpace(address))
                throw new ArgumentException("no address given");
            if (string.IsNullOrWhiteSpace(name))
                name = address;
            foreach (TreeNode existing in RemoteRoot.Nodes)
            {
                if (Kind(existing) == "repository" && string.Equals(Reflect.Get(existing.Tag, "Address") as string, address, StringComparison.OrdinalIgnoreCase))
                    throw new InvalidOperationException("this repository is already added");
            }
            var repositoryType = engine.Plugin.GetType().Assembly.GetType("Triggernometry.Repository", true);
            var repository = Activator.CreateInstance(repositoryType);
            Reflect.Set(repository, "Enabled", true);
            Reflect.Set(repository, "Address", address);
            Reflect.Set(repository, "Name", name);
            Reflect.Set(repository, "AllowProcessLaunch", false);
            Reflect.Set(repository, "AllowWindowMessages", false);
            Reflect.Set(repository, "AllowScriptExecution", false);
            Reflect.Set(repository, "AllowObsControl", false);
            Reflect.Set(repository, "AllowDiskOperations", false);
            Reflect.Set(repository, "KeepLocalBackup", true);
            Reflect.Set(repository, "NewBehavior", "AsDefined");
            Reflect.Set(repository, "UpdatePolicy", "Startup");
            Reflect.Set(repository, "AudioOutput", "NeverOverride");

            var node = new TreeNode
            {
                Text = name,
                Tag = repository,
                Checked = true,
                ImageIndex = UnavailableRepositoryIcon,
                SelectedImageIndex = UnavailableRepositoryIcon,
            };
            var folder = RemoteRoot.Tag;
            Reflect.Call(Reflect.Get(folder, "Repositories"), "Add", repository);
            Reflect.Set(repository, "Parent", folder);
            RemoteRoot.Nodes.Add(node);
            RemoteRoot.Expand();
            Reflect.Call(Interface, "RecolorStartingFromNode", RemoteRoot, RemoteRoot.Checked, true);
            Tree.Sort();
            Reflect.Call(Interface, "ForceUpdateRepository", node);
            engine.Save();
            return new Dictionary<string, object> { ["node"] = Id(node) };
        }

        string[] LogLines(int count)
        {
            if (count <= 0)
                count = 200;
            var store = (IDictionary)Reflect.Get(engine.Plugin, "log");
            var entries = new List<(DateTime Time, string Level, string Message)>();
            lock (store)
            {
                foreach (DictionaryEntry level in store)
                {
                    foreach (var entry in (IEnumerable)level.Value)
                        entries.Add(((DateTime)Reflect.Get(entry, "Timestamp"), level.Key.ToString(), (string)Reflect.Get(entry, "Message")));
                }
            }
            return entries
                .OrderBy(e => e.Time)
                .Skip(Math.Max(0, entries.Count - count))
                .Select(e => $"{e.Time:HH:mm:ss} {e.Level,-7} {e.Message}")
                .ToArray();
        }
    }
}
