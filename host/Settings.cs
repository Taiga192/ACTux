using Newtonsoft.Json.Linq;

static class Settings
{
    static readonly object Sync = new();
    static string file = "";
    static DateTime loadedVersion;
    static JObject current = new();

    public static void Init(string root)
    {
        file = Path.Combine(root, "state", "settings.json");
    }

    static JObject Load()
    {
        lock (Sync)
        {
            try
            {
                var modified = File.GetLastWriteTimeUtc(file);
                if (modified != loadedVersion)
                {
                    current = JObject.Parse(File.ReadAllText(file));
                    loadedVersion = modified;
                }
            }
            catch { }
            return current;
        }
    }

    public static T Val<T>(string path, T fallback)
    {
        try
        {
            var token = Load().SelectToken(path);
            if (token == null || token.Type == JTokenType.Null)
                return fallback;
            return token.ToObject<T>()!;
        }
        catch
        {
            return fallback;
        }
    }

    public static string LogFolder(string root)
    {
        var fallback = Path.Combine(root, "logs");
        var folder = Val("logFolder", "").Trim();
        if (folder == "")
            return fallback;
        if (folder == "~" || folder.StartsWith("~/"))
            folder = Environment.GetFolderPath(Environment.SpecialFolder.UserProfile) + folder[1..];
        try
        {
            Directory.CreateDirectory(folder);
            return Path.GetFullPath(folder);
        }
        catch (Exception e)
        {
            Console.WriteLine($"log folder {folder} unusable ({e.Message}), using {fallback}");
            return fallback;
        }
    }

    public static int Port()
    {
        if (int.TryParse(Environment.GetEnvironmentVariable("ACT_PORT"), out var port))
            return port;
        return Val("port", 10601);
    }

    public static void Cleanup(string root)
    {
        var rules = new[]
        {
            ("keepCapturesDays", "capture_*.pcap"),
            ("keepLogsDays", "Network_native_*.log"),
        };
        foreach (var (key, pattern) in rules)
        {
            var days = Val(key, 0.0);
            if (days <= 0)
                continue;
            var cutoff = DateTime.Now.AddDays(-days);
            int deleted = 0;
            foreach (var path in Directory.EnumerateFiles(LogFolder(root), pattern))
            {
                try
                {
                    if (File.GetLastWriteTime(path) < cutoff)
                    {
                        File.Delete(path);
                        deleted++;
                    }
                }
                catch { }
            }
            if (deleted > 0)
                Console.WriteLine($"deleted {deleted} {pattern} older than {days} days");
        }
    }
}
