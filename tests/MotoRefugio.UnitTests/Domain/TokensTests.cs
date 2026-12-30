using System.Security.Cryptography;
using System.Text;
using MotoRefugio.Web.Domain;
using Xunit;

namespace MotoRefugio.UnitTests.Domain;

public class TokensTests
{
    private static string NewKey() => Convert.ToHexString(RandomNumberGenerator.GetBytes(24));

    [Fact]
    public void NewToken_Is43Base64UrlCharactersWithoutPadding()
    {
        var token = Tokens.NewToken();

        Assert.Equal(43, token.Length);
        Assert.Matches("^[A-Za-z0-9_-]{43}$", token);
        Assert.True(Tokens.IsWellFormed(token));
    }

    [Fact]
    public void NewToken_DecodesToThirtyTwoBytes()
    {
        var token = Tokens.NewToken();
        var padded = token.Replace('-', '+').Replace('_', '/') + "=";

        Assert.Equal(32, Convert.FromBase64String(padded).Length);
    }

    [Fact]
    public void NewToken_DoesNotRepeat()
    {
        var tokens = Enumerable.Range(0, 200).Select(_ => Tokens.NewToken()).ToHashSet();

        Assert.Equal(200, tokens.Count);
    }

    [Fact]
    public void IsWellFormed_AcceptsManyGeneratedTokens()
    {
        for (var i = 0; i < 500; i++)
        {
            Assert.True(Tokens.IsWellFormed(Tokens.NewToken()));
        }
    }

    [Theory]
    [InlineData(null)]
    [InlineData("")]
    [InlineData("short")]
    public void IsWellFormed_RejectsMissingOrShortValues(string? value)
        => Assert.False(Tokens.IsWellFormed(value));

    [Fact]
    public void IsWellFormed_RejectsWrongLengthPaddingAndAlphabet()
    {
        var token = Tokens.NewToken();

        Assert.False(Tokens.IsWellFormed(token + "A"));
        Assert.False(Tokens.IsWellFormed(token[..42]));
        Assert.False(Tokens.IsWellFormed(token[..42] + "="));
        Assert.False(Tokens.IsWellFormed(token[..42] + "+"));
        Assert.False(Tokens.IsWellFormed(token[..41] + "/A"));
        Assert.False(Tokens.IsWellFormed(token[..41] + " A"));
        Assert.False(Tokens.IsWellFormed(token[..41] + "\u00e9A"));
    }

    [Fact]
    public void IsWellFormed_RejectsNonCanonicalLastCharacter()
    {
        var token = Tokens.NewToken();

        Assert.False(Tokens.IsWellFormed(token[..42] + "B"));
    }

    [Fact]
    public void Hash_IsSha256OfTheUtf8Bytes()
    {
        var token = Tokens.NewToken();

        var hash = Tokens.Hash(token);

        Assert.Equal(32, hash.Length);
        Assert.Equal(SHA256.HashData(Encoding.UTF8.GetBytes(token)), hash);
    }

    [Fact]
    public void Hash_DiffersForDifferentTokens()
        => Assert.NotEqual(Tokens.Hash(Tokens.NewToken()), Tokens.Hash(Tokens.NewToken()));

    [Fact]
    public void FixedTimeEquals_ComparesContentAndLength()
    {
        var a = Tokens.Hash(Tokens.NewToken());
        var copy = (byte[])a.Clone();
        var other = Tokens.Hash(Tokens.NewToken());

        Assert.True(Tokens.FixedTimeEquals(a, copy));
        Assert.False(Tokens.FixedTimeEquals(a, other));
        Assert.False(Tokens.FixedTimeEquals(a, a.AsSpan(0, 31)));
    }

    [Fact]
    public void HashKey_IsHmacSha256OfTheValue()
    {
        var key = NewKey();
        var value = Tokens.NewToken();

        var hash = Tokens.HashKey(key, value);

        Assert.Equal(32, hash.Length);
        Assert.Equal(HMACSHA256.HashData(Encoding.UTF8.GetBytes(key), Encoding.UTF8.GetBytes(value)), hash);
    }

    [Fact]
    public void HashKey_IsDeterministicAndDependsOnKeyAndValue()
    {
        var key = NewKey();
        var value = Tokens.NewToken();

        Assert.Equal(Tokens.HashKey(key, value), Tokens.HashKey(key, value));
        Assert.NotEqual(Tokens.HashKey(key, value), Tokens.HashKey(NewKey(), value));
        Assert.NotEqual(Tokens.HashKey(key, value), Tokens.HashKey(key, Tokens.NewToken()));
    }

    [Theory]
    [InlineData(null)]
    [InlineData("")]
    [InlineData("   ")]
    public void HashKey_RejectsBlankKeyNamingOnlyTheSetting(string? key)
    {
        var ex = Assert.Throws<ArgumentException>(() => Tokens.HashKey(key, "value"));

        Assert.Contains("Security:AbuseKey", ex.Message, StringComparison.Ordinal);
    }

    [Fact]
    public void HashKey_RejectsShortKeyWithoutRevealingIt()
    {
        var shortKey = Convert.ToHexString(RandomNumberGenerator.GetBytes(8));

        var ex = Assert.Throws<ArgumentException>(() => Tokens.HashKey(shortKey, "value"));

        Assert.Contains("Security:AbuseKey", ex.Message, StringComparison.Ordinal);
        Assert.DoesNotContain(shortKey, ex.Message, StringComparison.Ordinal);
    }
}
