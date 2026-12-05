using System;
using System.Collections;
using System.Collections.Generic;
using System.Globalization;
using System.Web.Script.Serialization;

namespace Triggers
{
    static class Json
    {
        static readonly JavaScriptSerializer Serializer = new JavaScriptSerializer { MaxJsonLength = int.MaxValue, RecursionLimit = 1000 };

        public static string Write(object value)
        {
            return Serializer.Serialize(value);
        }

        public static Dictionary<string, object> Read(string text)
        {
            return Serializer.DeserializeObject(text) as Dictionary<string, object>;
        }

        public static string Text(this Dictionary<string, object> message, string key)
        {
            return message != null && message.TryGetValue(key, out var value) && value != null ? Convert.ToString(value, CultureInfo.InvariantCulture) : null;
        }

        public static bool Flag(this Dictionary<string, object> message, string key)
        {
            return message != null && message.TryGetValue(key, out var value) && value is bool flag && flag;
        }

        public static double Number(this Dictionary<string, object> message, string key)
        {
            if (message == null || !message.TryGetValue(key, out var value) || value == null)
                return 0;
            if (value is string text)
                return double.TryParse(text, NumberStyles.Float, CultureInfo.InvariantCulture, out var parsed) ? parsed : 0;
            return Convert.ToDouble(value, CultureInfo.InvariantCulture);
        }

        public static Dictionary<string, object> Child(this Dictionary<string, object> message, string key)
        {
            return message != null && message.TryGetValue(key, out var value) ? value as Dictionary<string, object> : null;
        }

        public static IList List(this Dictionary<string, object> message, string key)
        {
            return message != null && message.TryGetValue(key, out var value) ? value as IList : null;
        }
    }
}
