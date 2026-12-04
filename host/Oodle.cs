using System.Runtime.InteropServices;
using Machina.FFXIV.Memory;
using Machina.FFXIV.Oodle;
using SignatureType = Machina.FFXIV.Memory.SignatureType;

static unsafe class N
{
    const string Lib = "oodle";

    [DllImport(Lib)] public static extern IntPtr pe_map(string path);
    [DllImport(Lib)] public static extern void set_alloc(IntPtr malloc, IntPtr free);
    [DllImport(Lib)] public static extern int c_size0(IntPtr function);
    [DllImport(Lib)] public static extern int c_size1(IntPtr function, int bits);
    [DllImport(Lib)] public static extern void c_setwin(IntPtr function, byte* data, int bits, byte* window, int size);
    [DllImport(Lib)] public static extern void c_train(IntPtr function, byte* state, byte* shared, IntPtr pointers, IntPtr sizes, int count);
    [DllImport(Lib)] public static extern int c_decode(IntPtr function, byte* state, byte* shared, IntPtr compressed, long compressedSize, byte* raw, long rawSize);
    [DllImport(Lib)] public static extern long c_encode(IntPtr function, byte* state, byte* shared, byte* raw, long rawSize, byte* compressed);
    [DllImport(Lib)] public static extern uint next_func(uint rva);
}

unsafe class Oodle : IOodleNative
{
    readonly Dictionary<byte[], IntPtr> aligned = new(ReferenceEqualityComparer.Instance as IEqualityComparer<byte[]>);
    Dictionary<SignatureType, int> functions = new();
    IntPtr image;
    IntPtr train;

    public int LastLen;
    public bool Initialized { get; set; }

    byte* Aligned(byte[] array)
    {
        lock (aligned)
        {
            if (!aligned.TryGetValue(array, out var copy))
            {
                copy = (IntPtr)NativeMemory.AlignedAlloc((nuint)array.Length + 256, 64);
                new Span<byte>((void*)copy, array.Length + 256).Clear();
                array.CopyTo(new Span<byte>((void*)copy, array.Length));
                aligned[array] = copy;
            }
            return (byte*)copy;
        }
    }

    IntPtr Function(string name) => image + functions.First(k => k.Key.ToString() == name).Value;

    public void Initialize(string path)
    {
        if (Initialized)
            return;
        image = N.pe_map(path);
        if (image == 0)
            throw new Exception("cannot map " + path);
        functions = new SigScan().Read(image);
        N.set_alloc(Function("OodleMalloc"), Function("OodleFree"));
        train = image + (int)N.next_func((uint)functions[SignatureType.OodleNetwork1TCP_State_Size]);
        if (functions.TryGetValue(SignatureType.OodleNetwork1TCP_Train, out var trainOffset))
            train = image + trainOffset;
        Initialized = true;
    }

    public void UnInitialize() { }

    public int OodleNetwork1UDP_State_Size() => N.c_size0(Function("OodleNetwork1UDP_State_Size"));

    public int OodleNetwork1TCP_State_Size() => N.c_size0(Function("OodleNetwork1TCP_State_Size"));

    public int OodleNetwork1_Shared_Size(int bits) => N.c_size1(Function("OodleNetwork1_Shared_Size"), bits);

    public void OodleNetwork1_Shared_SetWindow(byte[] data, int bits, byte[] window, int size)
    {
        N.c_setwin(Function("OodleNetwork1_Shared_SetWindow"), Aligned(data), bits, Aligned(window), size);
    }

    public void OodleNetwork1TCP_Train(byte[] state, byte[] shared, IntPtr pointers, IntPtr sizes, int count)
    {
        N.c_train(train, Aligned(state), Aligned(shared), pointers, sizes, count);
    }

    public void OodleNetwork1UDP_Train(byte[] state, byte[] shared, IntPtr pointers, IntPtr sizes, int count)
    {
        throw new NotSupportedException();
    }

    public bool OodleNetwork1TCP_Decode(byte[] state, byte[] shared, IntPtr compressed, int compressedSize, byte[] raw, int rawSize)
    {
        fixed (byte* output = raw)
            return N.c_decode(Function("OodleNetwork1TCP_Decode"), Aligned(state), Aligned(shared), compressed, compressedSize, output, rawSize) != 0;
    }

    public bool OodleNetwork1UDP_Decode(byte[] state, byte[] shared, IntPtr compressed, int compressedSize, byte[] raw, int rawSize)
    {
        throw new NotSupportedException();
    }

    public bool OodleNetwork1TCP_Encode(byte[] state, byte[] shared, byte[] raw, int rawSize, byte[] compressed)
    {
        fixed (byte* input = raw)
        fixed (byte* output = compressed)
        {
            LastLen = (int)N.c_encode(Function("OodleNetwork1TCP_Encode"), Aligned(state), Aligned(shared), input, rawSize, output);
            return LastLen > 0;
        }
    }

    public bool OodleNetwork1UDP_Encode(byte[] state, byte[] shared, byte[] raw, int rawSize, byte[] compressed)
    {
        throw new NotSupportedException();
    }
}
