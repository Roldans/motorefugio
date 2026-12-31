using System.Text.RegularExpressions;
using Microsoft.EntityFrameworkCore;
using MotoRefugio.Web.Data;
using Xunit;

namespace MotoRefugio.UnitTests.Model;

// Principle I, FR-054: the product has no price, fee, cost, donation or payment of any kind.
[Trait("Category", "Constitution")]
public partial class NoMoneyFieldsTests
{
    [GeneratedRegex("price|fee|cost|donation|payment", RegexOptions.IgnoreCase | RegexOptions.CultureInvariant)]
    private static partial Regex MoneyName();

    private static AppDbContext BuildContext()
    {
        var options = new DbContextOptionsBuilder<AppDbContext>().UseNpgsql("Host=localhost;Database=model_only").Options;
        return new AppDbContext(options);
    }

    [Fact]
    public void NoEntityPropertyIsNamedAfterMoney()
    {
        using var context = BuildContext();
        var entityTypes = context.Model.GetEntityTypes().ToList();

        // Guards against a vacuous pass: the model must actually contain the entities built so far.
        Assert.True(entityTypes.Count >= 14, $"Expected at least 14 entity types, found {entityTypes.Count}.");
        foreach (var expected in new[] { "Account", "SiteSetting", "JobLease", "AbuseLogEntry", "LegalTextVersion", "ConsentRecord", "Region", "City", "Listing", "ModeratorDecision" })
        {
            Assert.Contains(entityTypes, e => e.ClrType.Name == expected);
        }

        var offenders = entityTypes
            .SelectMany(e => e.GetProperties().Select(p => $"{e.ClrType.Name}.{p.Name}"))
            .Where(name => MoneyName().IsMatch(name[(name.IndexOf('.', StringComparison.Ordinal) + 1)..]))
            .ToList();

        Assert.Empty(offenders);
    }

    [Theory]
    [InlineData("Price")]
    [InlineData("UnitPrice")]
    [InlineData("BookingFee")]
    [InlineData("TotalCost")]
    [InlineData("Donation")]
    [InlineData("PaymentMethod")]
    public void TheDetector_FlagsMoneyNames(string name) => Assert.Matches(MoneyName(), name);
}
