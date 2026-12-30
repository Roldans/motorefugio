using System.Xml.Linq;
using Xunit;

namespace MotoRefugio.UnitTests.Web;

public class ResourceParityTests
{
    private static readonly string[] Languages = ["en", "es", "it"];

    private static Dictionary<string, string> Load(string language)
    {
        var dir = new DirectoryInfo(AppContext.BaseDirectory);
        while (dir is not null && !File.Exists(Path.Combine(dir.FullName, "MotoRefugio.sln")))
        {
            dir = dir.Parent;
        }

        Assert.NotNull(dir);
        var path = Path.Combine(dir.FullName, "src", "MotoRefugio.Web", "Resources", $"SharedResource.{language}.resx");
        return XDocument.Load(path).Root!.Elements("data")
            .ToDictionary(d => (string)d.Attribute("name")!, d => (string?)d.Element("value") ?? string.Empty);
    }

    [Fact]
    public void AllLanguages_HaveTheSameKeys()
    {
        var baseline = Load("en").Keys.Order().ToArray();
        foreach (var language in Languages)
        {
            Assert.Equal(baseline, Load(language).Keys.Order().ToArray());
        }
    }

    [Fact]
    public void AllLanguages_HaveNoEmptyValues()
    {
        foreach (var language in Languages)
        {
            Assert.All(Load(language), pair => Assert.False(string.IsNullOrWhiteSpace(pair.Value), $"{language}:{pair.Key}"));
        }
    }
}
