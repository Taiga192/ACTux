using System;
using System.IO;

namespace Triggers
{
    static class Log
    {
        static readonly object Lock = new object();
        static StreamWriter writer;

        public static void Open(string file)
        {
            Directory.CreateDirectory(Path.GetDirectoryName(file));
            writer = new StreamWriter(file, false) { AutoFlush = true };
        }

        public static void Write(string text)
        {
            lock (Lock)
                writer?.WriteLine($"{DateTime.Now:HH:mm:ss.fff} {text}");
        }
    }
}
