using MotoRefugio.Web.Auth;
using Xunit;

namespace MotoRefugio.UnitTests.Auth;

public class TargetPathTests
{
    private static bool Everything(string _) => true;

    private static bool Nothing(string _) => false;

    [Theory]
    [InlineData("/es/")]
    [InlineData("/en/signin/")]
    [InlineData("/it/legal/terms/?v=1")]
    [InlineData("/es/signup/?p=abc-_")]
    public void IsValidShape_AcceptsInternalLocalisedPaths(string path)
        => Assert.True(TargetPaths.IsValidShape(path));

    [Theory]
    [InlineData(null)]
    [InlineData("")]
    [InlineData("es/")]
    [InlineData("//example.invalid/es/")]
    [InlineData("/es//x")]
    [InlineData("/\\example.invalid")]
    [InlineData("/es/\\x")]
    [InlineData("https://example.invalid/es/")]
    [InlineData("/es/../admin")]
    [InlineData("/es/./x")]
    [InlineData("/es/%2e%2e/x")]
    [InlineData("/es/x#frag")]
    [InlineData("/es/x\r\nSet-Cookie: a=b")]
    [InlineData("/es/x\ty")]
    [InlineData("/es/\u00e9")]
    [InlineData("/s/abc")]
    [InlineData("/xx/")]
    [InlineData("/")]
    public void IsValidShape_RejectsEverythingElse(string? path)
        => Assert.False(TargetPaths.IsValidShape(path));

    [Fact]
    public void IsValidShape_EnforcesTheLengthLimit()
    {
        var atLimit = "/es/" + new string('a', TargetPaths.MaxLength - 4);
        Assert.Equal(TargetPaths.MaxLength, atLimit.Length);
        Assert.True(TargetPaths.IsValidShape(atLimit));
        Assert.False(TargetPaths.IsValidShape(atLimit + "a"));
    }

    [Fact]
    public void Resolve_KeepsAValidPathThatMatchesARoute()
        => Assert.Equal("/es/signin/", TargetPaths.Resolve("/es/signin/", "es", Everything));

    [Fact]
    public void Resolve_FallsBackToHomeWhenNoRouteMatches()
        => Assert.Equal("/it/", TargetPaths.Resolve("/es/nowhere/", "it", Nothing));

    [Fact]
    public void Resolve_FallsBackToHomeForABadShapeEvenIfARouteWouldMatch()
        => Assert.Equal("/en/", TargetPaths.Resolve("//example.invalid/es/", "en", Everything));

    [Fact]
    public void Resolve_MatchesTheRouteOnThePathPartOnly()
    {
        string? seen = null;
        var resolved = TargetPaths.Resolve("/es/signin/?next=1", "es", p =>
        {
            seen = p;
            return true;
        });

        Assert.Equal("/es/signin/?next=1", resolved);
        Assert.Equal("/es/signin/", seen);
    }

    [Fact]
    public void Resolve_NullPath_IsHome()
        => Assert.Equal("/es/", TargetPaths.Resolve(null, "es", Everything));

    [Theory]
    [InlineData("es", "/es/", "/es/signup/")]
    [InlineData("it", "/it/", "/it/signup/")]
    [InlineData("xx", "/es/", "/es/signup/")]
    public void HomeAndSignup_UseTheLanguageOrTheDefault(string language, string home, string signup)
    {
        Assert.Equal(home, TargetPaths.Home(language));
        Assert.Equal(signup, TargetPaths.Signup(language));
    }

    [Fact]
    public void Language_ReadsTheFirstSegment()
    {
        Assert.Equal("it", TargetPaths.Language("/it/x/"));
        Assert.Null(TargetPaths.Language("/zz/x/"));
    }
}
