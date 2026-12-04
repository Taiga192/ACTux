using System.IO.Compression;
using System.Reflection.Metadata;
using System.Reflection.PortableExecutable;
using System.Text.RegularExpressions;

var reader = new PEReader(File.OpenRead(args[0]));
var metadata = reader.GetMetadataReader();
var output = args[1];
Directory.CreateDirectory(output);
Console.WriteLine("version " + metadata.GetAssemblyDefinition().Version);

var embedded = new Regex(@"^costura\.([a-z0-9._]+\.dll)\.compressed$", RegexOptions.IgnoreCase);
var resources = reader.GetSectionData(reader.PEHeaders.CorHeader!.ResourcesDirectory.RelativeVirtualAddress);
int extracted = 0;
foreach (var handle in metadata.ManifestResources)
{
    var resource = metadata.GetManifestResource(handle);
    if (!resource.Implementation.IsNil)
        continue;
    var match = embedded.Match(metadata.GetString(resource.Name));
    if (!match.Success)
        continue;

    int length = resources.GetReader((int)resource.Offset, 4).ReadInt32();
    var compressed = resources.GetReader((int)resource.Offset + 4, length).ReadBytes(length);
    var dll = new MemoryStream();
    new DeflateStream(new MemoryStream(compressed), CompressionMode.Decompress).CopyTo(dll);

    var fileName = Path.GetFileName(match.Groups[1].Value.ToLowerInvariant());
    File.WriteAllBytes(Path.Combine(output, fileName), dll.ToArray());
    Console.WriteLine("extracted " + fileName);
    extracted++;
}
return extracted >= 8 ? 0 : 1;
