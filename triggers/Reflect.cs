using System;
using System.Linq;
using System.Linq.Expressions;
using System.Reflection;

namespace Triggers
{
    static class Reflect
    {
        const BindingFlags Everything = BindingFlags.Public | BindingFlags.NonPublic | BindingFlags.Instance | BindingFlags.Static;

        public static object Get(object target, string name)
        {
            return GetFrom(target.GetType(), target, name);
        }

        public static object GetStatic(Type type, string name)
        {
            return GetFrom(type, null, name);
        }

        public static void Set(object target, string name, object value)
        {
            SetOn(target.GetType(), target, name, value);
        }

        public static void SetStatic(Type type, string name, object value)
        {
            SetOn(type, null, name, value);
        }

        public static object Call(object target, string name, params object[] arguments)
        {
            return Method(target.GetType(), name, arguments.Length).Invoke(target, arguments);
        }

        public static object CallStatic(Type type, string name, params object[] arguments)
        {
            return Method(type, name, arguments.Length).Invoke(null, arguments);
        }

        public static bool Has(Type type, string name)
        {
            for (var current = type; current != null; current = current.BaseType)
            {
                if (current.GetMember(name, Everything | BindingFlags.DeclaredOnly).Length > 0)
                    return true;
            }
            return false;
        }

        public static object Enum(Type type, string value)
        {
            return System.Enum.Parse(type, value);
        }

        public static Type MemberType(Type type, string name)
        {
            var (property, field) = Find(type, name);
            return property?.PropertyType ?? field.FieldType;
        }

        public static Delegate Adapt(Type delegateType, object target, string methodName)
        {
            var invoke = delegateType.GetMethod("Invoke");
            var method = Method(target.GetType(), methodName, invoke.GetParameters().Length);
            var parameters = invoke.GetParameters().Select(p => Expression.Parameter(p.ParameterType, p.Name)).ToArray();
            var arguments = method.GetParameters().Select((p, i) => (Expression)Expression.Convert(parameters[i], p.ParameterType));
            Expression body = Expression.Call(Expression.Constant(target), method, arguments);
            if (invoke.ReturnType != typeof(void))
                body = Expression.Convert(body, invoke.ReturnType);
            return Expression.Lambda(delegateType, body, parameters).Compile();
        }

        static object GetFrom(Type type, object instance, string name)
        {
            var (property, field) = Find(type, name);
            return property != null ? property.GetValue(instance, null) : field.GetValue(instance);
        }

        static void SetOn(Type type, object instance, string name, object value)
        {
            var (property, field) = Find(type, name);
            var memberType = property?.PropertyType ?? field.FieldType;
            if (value is string text && memberType.IsEnum)
                value = System.Enum.Parse(memberType, text);
            if (property != null)
                property.SetValue(instance, value, null);
            else
                field.SetValue(instance, value);
        }

        static (PropertyInfo, FieldInfo) Find(Type type, string name)
        {
            for (var current = type; current != null; current = current.BaseType)
            {
                var property = current.GetProperty(name, Everything | BindingFlags.DeclaredOnly);
                if (property != null)
                    return (property, null);
                var field = current.GetField(name, Everything | BindingFlags.DeclaredOnly);
                if (field != null)
                    return (null, field);
            }
            throw new MissingMemberException(type.Name, name);
        }

        static MethodInfo Method(Type type, string name, int parameterCount)
        {
            for (var current = type; current != null; current = current.BaseType)
            {
                var method = current.GetMethods(Everything | BindingFlags.DeclaredOnly)
                    .FirstOrDefault(m => m.Name == name && m.GetParameters().Length == parameterCount);
                if (method != null)
                    return method;
            }
            throw new MissingMethodException(type.Name, name);
        }
    }
}
