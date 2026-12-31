using Microsoft.EntityFrameworkCore;
using Microsoft.Extensions.Configuration;
using MotoRefugio.IntegrationTests.Infrastructure;
using MotoRefugio.Web.Cli;
using MotoRefugio.Web.Data.Entities;
using Xunit;

namespace MotoRefugio.IntegrationTests.Cli;

public class SeedSyntheticTests(AppFactory factory) : IClassFixture<AppFactory>
{
    private static CancellationToken Ct => TestContext.Current.CancellationToken;

    private (int Code, string Out, string Err) Run(string environment)
    {
        var config = new ConfigurationBuilder()
            .AddInMemoryCollection(new Dictionary<string, string?> { ["ConnectionStrings:Main"] = factory.Database.ConnectionString })
            .Build();
        using var stdout = new StringWriter();
        using var stderr = new StringWriter();
        var code = SeedSynthetic.RunVerb(config, environment, stdout, stderr);
        return (code, stdout.ToString(), stderr.ToString());
    }

    private async Task<int[]> CountsAsync()
    {
        await using var db = factory.CreateDbContext();
        return
        [
            await db.Set<Account>().CountAsync(Ct),
            await db.Set<Listing>().CountAsync(Ct),
            await db.Set<Region>().CountAsync(Ct),
            await db.Set<City>().CountAsync(Ct),
        ];
    }

    [Fact]
    public async Task InDevelopment_CreatesAModerator_AndOneListingPerStatus_WithSyntheticAddressesOnly()
    {
        TestEnvironment.RequireDatabase();

        var first = Run("Development");

        Assert.Equal(CommandRunner.Ok, first.Code);
        await using var db = factory.CreateDbContext();
        var accounts = await db.Set<Account>().AsNoTracking().ToListAsync(Ct);
        Assert.Single(accounts, a => a.IsModerator);
        Assert.All(accounts, a => Assert.EndsWith(SeedSynthetic.Domain, a.Email, StringComparison.Ordinal));
        var listings = await db.Set<Listing>().AsNoTracking().ToListAsync(Ct);
        foreach (var status in new[] { ListingStatuses.Pending, ListingStatuses.Rejected, ListingStatuses.Paused })
        {
            Assert.Single(listings, l => l.Status == status);
        }

        var approved = listings.Where(l => l.Status == ListingStatuses.Approved).ToList();
        Assert.True(approved.Count >= 2);
        Assert.True(approved.Select(l => l.CityId).Distinct().Count() >= 2);
        Assert.Contains(listings, l => l.Status == ListingStatuses.Rejected && !string.IsNullOrWhiteSpace(l.RejectionReason));
        var regions = await db.Set<Region>().AsNoTracking().Where(r => r.IsOpen).Select(r => r.Country).Distinct().ToListAsync(Ct);
        Assert.Contains("ES", regions);
        Assert.Contains("IT", regions);
        Assert.Contains("accounts", first.Out, StringComparison.Ordinal);
    }

    [Fact]
    public async Task ASecondRun_AddsNothing()
    {
        TestEnvironment.RequireDatabase();
        Assert.Equal(CommandRunner.Ok, Run("Development").Code);
        var before = await CountsAsync();

        var second = Run("Development");

        Assert.Equal(CommandRunner.Ok, second.Code);
        Assert.Equal(before, await CountsAsync());
        Assert.Contains("(0 accounts, 0 cities, 0 listings created)", second.Out, StringComparison.Ordinal);
    }

    [Fact]
    public async Task OutsideDevelopment_RefusesAndWritesNothing()
    {
        TestEnvironment.RequireDatabase();
        var before = await CountsAsync();

        var result = Run("Production");

        Assert.Equal(CommandRunner.Refused, result.Code);
        Assert.Equal(before, await CountsAsync());
    }
}
