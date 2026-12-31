using MotoRefugio.Web.Accounts;
using Xunit;

namespace MotoRefugio.UnitTests.Accounts;

public class AccountRulesTests
{
    [Theory]
    [InlineData("Rider", PseudonymCheck.Ok)]
    [InlineData("  Rider  ", PseudonymCheck.Ok)]
    [InlineData("abc", PseudonymCheck.Ok)]
    [InlineData("Ruta 66 y 1234", PseudonymCheck.Ok)]
    [InlineData(null, PseudonymCheck.Empty)]
    [InlineData("   ", PseudonymCheck.Empty)]
    [InlineData("ab", PseudonymCheck.TooShort)]
    [InlineData("abcdefghijklmnopqrstuvwxyzabcde", PseudonymCheck.TooLong)]
    [InlineData("rider@home", PseudonymCheck.LooksLikeEmail)]
    [InlineData("6123456", PseudonymCheck.LooksLikePhone)]
    [InlineData("+34 612 34 56 78", PseudonymCheck.LooksLikePhone)]
    [InlineData("a1b2c3d4e5f6g7", PseudonymCheck.LooksLikePhone)]
    [InlineData("rid\ter", PseudonymCheck.Invalid)]
    [InlineData("\u0661\u0662\u0663\u0664\u0665\u0666\u0667", PseudonymCheck.LooksLikePhone)]
    [InlineData("\uFF11\uFF12\uFF13\uFF14\uFF15\uFF16\uFF17", PseudonymCheck.LooksLikePhone)]
    [InlineData("rider\uFF20home", PseudonymCheck.LooksLikeEmail)]
    [InlineData("rider\uFE6Bhome", PseudonymCheck.LooksLikeEmail)]
    [InlineData("ri\u200Bder", PseudonymCheck.Invalid)]
    [InlineData("ri\u200Dder", PseudonymCheck.Invalid)]
    [InlineData("ri\uFEFFder", PseudonymCheck.Invalid)]
    public void ValidatePseudonym_ClassifiesTheInput(string? raw, PseudonymCheck expected)
    {
        var result = AccountRules.ValidatePseudonym(raw);

        Assert.Equal(expected, result.Check);
        Assert.Equal(expected == PseudonymCheck.Ok, result.IsOk);
    }

    [Fact]
    public void ValidatePseudonym_ReturnsTheTrimmedValue()
        => Assert.Equal("Rider", AccountRules.ValidatePseudonym("  Rider ").Value);

    [Fact]
    public void NormaliseLanguages_DeduplicatesAndKeepsOrder()
        => Assert.Equal(["it", "es"], AccountRules.NormaliseLanguages(["it", "es", "it"])!);

    [Theory]
    [InlineData("xx")]
    [InlineData("ES")]
    public void NormaliseLanguages_RefusesUnknownCodes(string code)
        => Assert.Null(AccountRules.NormaliseLanguages(["es", code]));

    [Fact]
    public void NormaliseLanguages_RefusesANullElement()
    {
        Assert.Null(AccountRules.NormaliseLanguages(new string?[] { null }));
        Assert.Null(AccountRules.NormaliseLanguages(new string?[] { "es", null }));
    }

    [Fact]
    public void NormaliseLanguages_RefusesAnEmptySet()
    {
        Assert.Null(AccountRules.NormaliseLanguages([]));
        Assert.Null(AccountRules.NormaliseLanguages(null));
    }

    [Theory]
    [InlineData(null, BikeCheck.Empty)]
    [InlineData("", BikeCheck.Empty)]
    [InlineData("   ", BikeCheck.Empty)]
    [InlineData("Synthetic\tTourer", BikeCheck.Invalid)]
    [InlineData("Synthetic\u200BTourer", BikeCheck.Invalid)]
    public void ValidateBike_RefusesEmptyAndControlCharacters(string? raw, BikeCheck expected)
        => Assert.Equal(expected, AccountRules.ValidateBike(raw).Check);

    [Fact]
    public void ValidateBike_LimitIs80AfterTrimming()
    {
        Assert.Equal(new string('b', 80), AccountRules.ValidateBike(" " + new string('b', 80) + " ").Value);
        Assert.Equal(BikeCheck.TooLong, AccountRules.ValidateBike(new string('b', 81)).Check);
    }
}
