using Microsoft.EntityFrameworkCore;
using MotoRefugio.IntegrationTests.Infrastructure;
using MotoRefugio.Web.Data.Entities;
using Npgsql;
using Xunit;

namespace MotoRefugio.IntegrationTests.Data;

public class ContactRequestConstraintTests(AppFactory factory) : IClassFixture<AppFactory>
{
    private static readonly DateOnly Arrival = new(2027, 3, 10);

    private static CancellationToken Ct => TestContext.Current.CancellationToken;

    private async Task<(Account Traveller, Account Host, Listing Listing)> ArrangeAsync()
    {
        TestEnvironment.RequireDatabase();
        var traveller = await AuthTestSupport.AddAccountAsync(factory, b => b.AsTraveller().WithBike("Synthetic Tourer 650"));
        var host = await AuthTestSupport.AddAccountAsync(factory);
        var city = await ListingTestSupport.AddCityAsync(factory);
        var listing = ListingTestSupport.NewListing(host.Id, city.Id, l => l.Status = ListingStatuses.Approved);
        await ListingTestSupport.InsertAsync(factory, listing);
        return (traveller, host, listing);
    }

    private static ContactRequest NewRequest(Account traveller, Account host, Listing? listing, Action<ContactRequest>? configure = null)
    {
        var request = new ContactRequest
        {
            TravellerId = traveller.Id,
            HostId = host.Id,
            ListingId = listing?.Id,
            ArrivalOn = Arrival,
            DepartureOn = Arrival.AddDays(2),
            People = 2,
            Message = "Synthetic request.",
            State = ContactRequestStates.Pending,
            SentAt = SentAt,
        };
        configure?.Invoke(request);
        return request;
    }

    private static readonly DateTimeOffset SentAt = new(2027, 1, 5, 10, 0, 0, TimeSpan.Zero);

    private async Task<PostgresException> ViolationAsync(Action<ContactRequest> configure)
    {
        var (traveller, host, listing) = await ArrangeAsync();
        return await ListingTestSupport.ViolationOfAsync(
            () => ListingTestSupport.InsertAsync(factory, NewRequest(traveller, host, listing, configure)));
    }

    [Fact]
    public async Task AValidRequest_IsStored()
    {
        var (traveller, host, listing) = await ArrangeAsync();
        var request = NewRequest(traveller, host, listing);
        await ListingTestSupport.InsertAsync(factory, request);
        await using var db = factory.CreateDbContext();
        var saved = await db.Set<ContactRequest>().AsNoTracking().SingleAsync(r => r.Id == request.Id, Ct);
        Assert.Equal(ContactRequestStates.Pending, saved.State);
        Assert.False(saved.HostSharesEmail);
        Assert.False(saved.TravellerSharesEmail);
    }

    [Theory]
    [InlineData(0)]
    [InlineData(6)]
    public async Task PeopleOutsideOneToFive_ViolatesTheCheck(short people)
    {
        var ex = await ViolationAsync(r => r.People = people);
        Assert.Equal(PostgresErrorCodes.CheckViolation, ex.SqlState);
        Assert.Equal("ck_contact_request_people", ex.ConstraintName);
    }

    [Theory]
    [InlineData(1)]
    [InlineData(5)]
    public async Task PeopleAtTheLimits_Passes(short people)
    {
        var (traveller, host, listing) = await ArrangeAsync();
        await ListingTestSupport.InsertAsync(factory, NewRequest(traveller, host, listing, r => r.People = people));
    }

    [Theory]
    [InlineData("draft")]
    [InlineData("PENDING")]
    [InlineData("")]
    public async Task AnInvalidState_ViolatesTheStateCheck(string state)
    {
        var ex = await ViolationAsync(r => r.State = state);
        Assert.Equal(PostgresErrorCodes.CheckViolation, ex.SqlState);
        Assert.Equal("ck_contact_request_state", ex.ConstraintName);
    }

    [Theory]
    [InlineData(ContactRequestStates.Pending)]
    [InlineData(ContactRequestStates.Accepted)]
    [InlineData(ContactRequestStates.Declined)]
    [InlineData(ContactRequestStates.Expired)]
    [InlineData(ContactRequestStates.Withdrawn)]
    [InlineData(ContactRequestStates.Cancelled)]
    public async Task EverySixState_Passes(string state)
    {
        var (traveller, host, listing) = await ArrangeAsync();
        await ListingTestSupport.InsertAsync(factory, NewRequest(traveller, host, listing, r => r.State = state));
    }

    [Theory]
    [InlineData(0)]
    [InlineData(-1)]
    public async Task DepartureNotAfterArrival_ViolatesTheDatesCheck(int offsetDays)
    {
        var ex = await ViolationAsync(r => r.DepartureOn = r.ArrivalOn.AddDays(offsetDays));
        Assert.Equal(PostgresErrorCodes.CheckViolation, ex.SqlState);
        Assert.Equal("ck_contact_request_dates", ex.ConstraintName);
    }

    [Fact]
    public async Task AMessageOver500Characters_IsRefused()
    {
        var (traveller, host, listing) = await ArrangeAsync();
        var ex = await Assert.ThrowsAsync<DbUpdateException>(() => ListingTestSupport.InsertAsync(
            factory, NewRequest(traveller, host, listing, r => r.Message = new string('m', 501))));
        Assert.Equal(PostgresErrorCodes.StringDataRightTruncation, Assert.IsType<PostgresException>(ex.InnerException).SqlState);
    }

    [Fact]
    public async Task DeletingTheListing_KeepsTheRequest_AndNullsTheListingId()
    {
        var (traveller, host, listing) = await ArrangeAsync();
        var request = NewRequest(traveller, host, listing);
        await ListingTestSupport.InsertAsync(factory, request);

        await using (var db = factory.CreateDbContext())
        {
            Assert.Equal(1, await db.Set<Listing>().Where(l => l.Id == listing.Id).ExecuteDeleteAsync(Ct));
        }

        await using var check = factory.CreateDbContext();
        var saved = await check.Set<ContactRequest>().AsNoTracking().SingleAsync(r => r.Id == request.Id, Ct);
        Assert.Null(saved.ListingId);
        Assert.Equal(host.Id, saved.HostId);
    }

    [Theory]
    [InlineData(true)]
    [InlineData(false)]
    public async Task DeletingEitherAccount_DeletesTheRequest(bool deleteTraveller)
    {
        var (traveller, host, listing) = await ArrangeAsync();
        var request = NewRequest(traveller, host, listing);
        await ListingTestSupport.InsertAsync(factory, request);

        await using (var db = factory.CreateDbContext())
        {
            var id = deleteTraveller ? traveller.Id : host.Id;
            Assert.Equal(1, await db.Set<Account>().Where(a => a.Id == id).ExecuteDeleteAsync(Ct));
        }

        await using var check = factory.CreateDbContext();
        Assert.False(await check.Set<ContactRequest>().AnyAsync(r => r.Id == request.Id, Ct));
    }
}

public class StayRecordConstraintTests(AppFactory factory) : IClassFixture<AppFactory>
{
    private static readonly DateOnly Arrival = new(2027, 3, 10);

    private static CancellationToken Ct => TestContext.Current.CancellationToken;

    private async Task<(Account Host, Account Traveller)> ArrangeAsync()
    {
        TestEnvironment.RequireDatabase();
        return (await AuthTestSupport.AddAccountAsync(factory), await AuthTestSupport.AddAccountAsync(factory, b => b.AsTraveller().WithBike("Synthetic Tourer 650")));
    }

    private static StayRecord NewStay(Account host, Account traveller, Action<StayRecord>? configure = null)
    {
        var stay = new StayRecord { HostId = host.Id, TravellerId = traveller.Id, ArrivalOn = Arrival, DepartureOn = Arrival.AddDays(3) };
        configure?.Invoke(stay);
        return stay;
    }

    [Fact]
    public async Task AValidStay_IsStored_WithNoInvitationDate()
    {
        var (host, traveller) = await ArrangeAsync();
        var stay = NewStay(host, traveller);
        await ListingTestSupport.InsertAsync(factory, stay);
        await using var db = factory.CreateDbContext();
        Assert.Null((await db.Set<StayRecord>().AsNoTracking().SingleAsync(s => s.Id == stay.Id, Ct)).InvitedOn);
    }

    [Theory]
    [InlineData(0)]
    [InlineData(-2)]
    public async Task DepartureNotAfterArrival_ViolatesTheDatesCheck(int offsetDays)
    {
        var (host, traveller) = await ArrangeAsync();
        var ex = await ListingTestSupport.ViolationOfAsync(() => ListingTestSupport.InsertAsync(
            factory, NewStay(host, traveller, s => s.DepartureOn = s.ArrivalOn.AddDays(offsetDays))));
        Assert.Equal(PostgresErrorCodes.CheckViolation, ex.SqlState);
        Assert.Equal("ck_stay_record_dates", ex.ConstraintName);
    }

    [Theory]
    [InlineData(true)]
    [InlineData(false)]
    public async Task DeletingEitherAccount_DeletesTheStay(bool deleteTraveller)
    {
        var (host, traveller) = await ArrangeAsync();
        var stay = NewStay(host, traveller);
        await ListingTestSupport.InsertAsync(factory, stay);

        await using (var db = factory.CreateDbContext())
        {
            var id = deleteTraveller ? traveller.Id : host.Id;
            Assert.Equal(1, await db.Set<Account>().Where(a => a.Id == id).ExecuteDeleteAsync(Ct));
        }

        await using var check = factory.CreateDbContext();
        Assert.False(await check.Set<StayRecord>().AnyAsync(s => s.Id == stay.Id, Ct));
    }
}

public class BlockConstraintTests(AppFactory factory) : IClassFixture<AppFactory>
{
    private static CancellationToken Ct => TestContext.Current.CancellationToken;

    private async Task<(Account Blocker, Account Blocked)> ArrangeAsync()
    {
        TestEnvironment.RequireDatabase();
        return (await AuthTestSupport.AddAccountAsync(factory), await AuthTestSupport.AddAccountAsync(factory));
    }

    [Fact]
    public async Task ABlock_IsStored_AndTheReverseDirectionIsAnotherBlock()
    {
        var (a, b) = await ArrangeAsync();
        await ListingTestSupport.InsertAsync(factory, new Block { BlockerId = a.Id, BlockedId = b.Id });
        await ListingTestSupport.InsertAsync(factory, new Block { BlockerId = b.Id, BlockedId = a.Id });
        await using var db = factory.CreateDbContext();
        Assert.Equal(2, await db.Set<Block>().CountAsync(x => x.BlockerId == a.Id || x.BlockerId == b.Id, Ct));
    }

    [Fact]
    public async Task TheSamePairTwice_ViolatesTheUniqueIndex()
    {
        var (a, b) = await ArrangeAsync();
        await ListingTestSupport.InsertAsync(factory, new Block { BlockerId = a.Id, BlockedId = b.Id });
        var ex = await ListingTestSupport.ViolationOfAsync(
            () => ListingTestSupport.InsertAsync(factory, new Block { BlockerId = a.Id, BlockedId = b.Id }));
        Assert.Equal(PostgresErrorCodes.UniqueViolation, ex.SqlState);
        Assert.Equal("ix_block_blocker_id_blocked_id", ex.ConstraintName);
    }

    [Fact]
    public async Task BlockingOneself_ViolatesTheNotSelfCheck()
    {
        var (a, _) = await ArrangeAsync();
        var ex = await ListingTestSupport.ViolationOfAsync(
            () => ListingTestSupport.InsertAsync(factory, new Block { BlockerId = a.Id, BlockedId = a.Id }));
        Assert.Equal(PostgresErrorCodes.CheckViolation, ex.SqlState);
        Assert.Equal("ck_block_not_self", ex.ConstraintName);
    }

    [Theory]
    [InlineData(true)]
    [InlineData(false)]
    public async Task DeletingEitherAccount_DeletesTheBlock(bool deleteBlocker)
    {
        var (a, b) = await ArrangeAsync();
        var block = new Block { BlockerId = a.Id, BlockedId = b.Id };
        await ListingTestSupport.InsertAsync(factory, block);

        await using (var db = factory.CreateDbContext())
        {
            var id = deleteBlocker ? a.Id : b.Id;
            Assert.Equal(1, await db.Set<Account>().Where(x => x.Id == id).ExecuteDeleteAsync(Ct));
        }

        await using var check = factory.CreateDbContext();
        Assert.False(await check.Set<Block>().AnyAsync(x => x.Id == block.Id, Ct));
    }
}
