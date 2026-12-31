using Microsoft.EntityFrameworkCore;
using MotoRefugio.IntegrationTests.Infrastructure;
using MotoRefugio.Web.Data.Entities;
using Npgsql;
using Xunit;

namespace MotoRefugio.IntegrationTests.Data;

public class ListingConstraintTests(AppFactory factory) : IClassFixture<AppFactory>
{
    private static CancellationToken Ct => TestContext.Current.CancellationToken;

    private async Task<(Account Host, City City)> ArrangeAsync()
    {
        TestEnvironment.RequireDatabase();
        return (await AuthTestSupport.AddAccountAsync(factory), await ListingTestSupport.AddCityAsync(factory));
    }

    private async Task<PostgresException> InsertViolationAsync(Action<Listing> configure)
    {
        var (host, city) = await ArrangeAsync();
        return await ListingTestSupport.ViolationOfAsync(
            () => ListingTestSupport.InsertAsync(factory, ListingTestSupport.NewListing(host.Id, city.Id, configure)));
    }

    [Fact]
    public async Task AValidListing_IsStored()
    {
        var (host, city) = await ArrangeAsync();
        await ListingTestSupport.InsertAsync(factory, ListingTestSupport.NewListing(host.Id, city.Id));
        await using var db = factory.CreateDbContext();
        Assert.Equal(ListingStatuses.Pending, (await db.Set<Listing>().SingleAsync(l => l.HostId == host.Id, Ct)).Status);
    }

    [Fact]
    public async Task OfferingNothing_ViolatesTheOfferCheck()
    {
        var ex = await InsertViolationAsync(l => l.OffersSofa = false);
        Assert.Equal(PostgresErrorCodes.CheckViolation, ex.SqlState);
        Assert.Equal("ck_listing_offers_something", ex.ConstraintName);
    }

    [Theory]
    [InlineData(false, true, false)]
    [InlineData(false, false, true)]
    [InlineData(true, true, true)]
    public async Task AnyOneOffer_Passes(bool sofa, bool room, bool tent)
    {
        var (host, city) = await ArrangeAsync();
        await ListingTestSupport.InsertAsync(factory, ListingTestSupport.NewListing(host.Id, city.Id, l =>
        {
            l.OffersSofa = sofa;
            l.OffersRoom = room;
            l.OffersTent = tent;
        }));
    }

    [Theory]
    [InlineData(0)]
    [InlineData(6)]
    public async Task MaxPeopleOutsideOneToFive_ViolatesTheCheck(short people)
    {
        var ex = await InsertViolationAsync(l => l.MaxPeople = people);
        Assert.Equal(PostgresErrorCodes.CheckViolation, ex.SqlState);
        Assert.Equal("ck_listing_max_people", ex.ConstraintName);
    }

    [Theory]
    [InlineData(1)]
    [InlineData(5)]
    public async Task MaxPeopleAtTheLimits_Passes(short people)
    {
        var (host, city) = await ArrangeAsync();
        await ListingTestSupport.InsertAsync(factory, ListingTestSupport.NewListing(host.Id, city.Id, l => l.MaxPeople = people));
    }

    [Theory]
    [InlineData(0)]
    [InlineData(8)]
    public async Task MaxNightsOutsideOneToSeven_ViolatesTheCheck(short nights)
    {
        var ex = await InsertViolationAsync(l => l.MaxNights = nights);
        Assert.Equal(PostgresErrorCodes.CheckViolation, ex.SqlState);
        Assert.Equal("ck_listing_max_nights", ex.ConstraintName);
    }

    [Theory]
    [InlineData(1)]
    [InlineData(7)]
    public async Task MaxNightsAtTheLimits_Passes(short nights)
    {
        var (host, city) = await ArrangeAsync();
        await ListingTestSupport.InsertAsync(factory, ListingTestSupport.NewListing(host.Id, city.Id, l => l.MaxNights = nights));
    }

    [Theory]
    [InlineData("draft")]
    [InlineData("APPROVED")]
    [InlineData("")]
    public async Task AnInvalidStatus_ViolatesTheStatusCheck(string status)
    {
        var ex = await InsertViolationAsync(l => l.Status = status);
        Assert.Equal(PostgresErrorCodes.CheckViolation, ex.SqlState);
        Assert.Equal("ck_listing_status", ex.ConstraintName);
    }

    [Theory]
    [InlineData(ListingStatuses.Pending)]
    [InlineData(ListingStatuses.Approved)]
    [InlineData(ListingStatuses.Paused)]
    public async Task EveryNonRejectedStatus_NeedsNoReason(string status)
    {
        var (host, city) = await ArrangeAsync();
        await ListingTestSupport.InsertAsync(factory, ListingTestSupport.NewListing(host.Id, city.Id, l => l.Status = status));
    }

    [Theory]
    [InlineData(null)]
    [InlineData("")]
    [InlineData("   ")]
    [InlineData("\t\n")]
    public async Task Rejected_WithoutAWrittenReason_ViolatesTheReasonCheck(string? reason)
    {
        var ex = await InsertViolationAsync(l =>
        {
            l.Status = ListingStatuses.Rejected;
            l.RejectionReason = reason;
        });
        Assert.Equal(PostgresErrorCodes.CheckViolation, ex.SqlState);
        Assert.Equal("ck_listing_rejection_reason", ex.ConstraintName);
    }

    [Fact]
    public async Task Rejected_WithAReason_Passes()
    {
        var (host, city) = await ArrangeAsync();
        await ListingTestSupport.InsertAsync(factory, ListingTestSupport.NewListing(host.Id, city.Id, l =>
        {
            l.Status = ListingStatuses.Rejected;
            l.RejectionReason = "The house rules are not acceptable.";
        }));
    }

    [Fact]
    public async Task AHostCannotHaveTwoListings()
    {
        var (host, city) = await ArrangeAsync();
        await ListingTestSupport.InsertAsync(factory, ListingTestSupport.NewListing(host.Id, city.Id));
        var ex = await ListingTestSupport.ViolationOfAsync(
            () => ListingTestSupport.InsertAsync(factory, ListingTestSupport.NewListing(host.Id, city.Id)));
        Assert.Equal(PostgresErrorCodes.UniqueViolation, ex.SqlState);
    }

    [Fact]
    public async Task DeletingTheHost_DeletesTheListing()
    {
        var (host, city) = await ArrangeAsync();
        await ListingTestSupport.InsertAsync(factory, ListingTestSupport.NewListing(host.Id, city.Id));

        await using (var db = factory.CreateDbContext())
        {
            Assert.Equal(1, await db.Set<Account>().Where(a => a.Id == host.Id).ExecuteDeleteAsync(Ct));
        }

        await using var check = factory.CreateDbContext();
        Assert.False(await check.Set<Listing>().AnyAsync(l => l.HostId == host.Id, Ct));
        Assert.True(await check.Set<City>().AnyAsync(c => c.Id == city.Id, Ct));
    }

    [Fact]
    public async Task DeletingACityWithAListing_IsRestricted()
    {
        var (host, city) = await ArrangeAsync();
        await ListingTestSupport.InsertAsync(factory, ListingTestSupport.NewListing(host.Id, city.Id));

        await using var db = factory.CreateDbContext();
        var ex = await Assert.ThrowsAsync<PostgresException>(
            () => db.Set<City>().Where(c => c.Id == city.Id).ExecuteDeleteAsync(Ct));
        Assert.Equal(PostgresErrorCodes.RestrictViolation, ex.SqlState);
    }

    [Fact]
    public async Task DeletingARegionWithCities_IsRestricted()
    {
        var (_, city) = await ArrangeAsync();
        await using var db = factory.CreateDbContext();
        var ex = await Assert.ThrowsAsync<PostgresException>(
            () => db.Set<Region>().Where(r => r.Id == city.RegionId).ExecuteDeleteAsync(Ct));
        Assert.Equal(PostgresErrorCodes.RestrictViolation, ex.SqlState);
    }

    [Fact]
    public async Task ARegionOutsideSpainAndItaly_ViolatesTheCountryCheck()
    {
        TestEnvironment.RequireDatabase();
        var ex = await ListingTestSupport.ViolationOfAsync(() => ListingTestSupport.InsertAsync(
            factory, new Region { Code = "XX-1", Country = "FR", NameEs = "a", NameIt = "a", NameEn = "a" }));
        Assert.Equal("ck_region_country", ex.ConstraintName);
    }
}
