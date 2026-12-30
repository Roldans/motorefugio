using MotoRefugio.Web.Web;
using Xunit;

namespace MotoRefugio.UnitTests.Web;

public class SupportedLanguagesTests
{
    [Theory]
    [InlineData("it-IT", "it")]
    [InlineData("en-GB,en;q=0.8", "en")]
    [InlineData("fr,it;q=0.5", "it")]
    [InlineData("it;q=0.4,en;q=0.9", "en")]
    [InlineData("es;q=0,it;q=0.3", "it")]
    [InlineData("es;q=0", "es")]
    [InlineData("fr-FR,de", "es")]
    [InlineData("*", "es")]
    [InlineData("EN", "en")]
    [InlineData(null, "es")]
    [InlineData("", "es")]
    [InlineData("   ", "es")]
    public void Pick_ChoosesTheBestSupportedLanguage(string? header, string expected)
        => Assert.Equal(expected, SupportedLanguages.Pick(header));

    [Theory]
    [InlineData(";;;")]
    [InlineData("it;q=abc")]
    [InlineData("en;q=")]
    [InlineData(",,,")]
    [InlineData("\u0001\u0002")]
    [InlineData("it;q=9999999999999999999999")]
    public void Pick_NeverThrowsOnMalformedHeaders(string header)
    {
        var result = SupportedLanguages.Pick(header);
        Assert.Contains(result, SupportedLanguages.All);
    }
}
