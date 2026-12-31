using System.Security.Cryptography;
using Xunit;

namespace MotoRefugio.UnitTests.Web;

public class VendorChecksumsTests
{
    private static string VendorDirectory()
    {
        var dir = new DirectoryInfo(AppContext.BaseDirectory);
        while (dir is not null && !File.Exists(Path.Combine(dir.FullName, "MotoRefugio.sln")))
        {
            dir = dir.Parent;
        }

        Assert.NotNull(dir);
        return Path.Combine(dir.FullName, "src", "MotoRefugio.Web", "wwwroot", "vendor");
    }

    [Fact]
    public void EveryVendoredFile_MatchesItsPinnedChecksum_AndNoFileIsUnlisted()
    {
        var vendor = VendorDirectory();
        var listed = new List<string>();
        foreach (var line in File.ReadAllLines(Path.Combine(vendor, "CHECKSUMS.sha256")).Where(l => l.Length > 0))
        {
            var parts = line.Split("  ", 2);
            Assert.Equal(2, parts.Length);
            var path = Path.GetFullPath(Path.Combine(vendor, parts[1]));
            Assert.Equal(parts[0], Convert.ToHexStringLower(SHA256.HashData(File.ReadAllBytes(path))));
            listed.Add(path);
        }

        var onDisk = Directory.GetFiles(vendor, "*", SearchOption.AllDirectories)
            .Where(f => !f.EndsWith("CHECKSUMS.sha256", StringComparison.Ordinal) && !f.EndsWith("VERSIONS.md", StringComparison.Ordinal));
        Assert.Empty(onDisk.Except(listed));
    }
}
