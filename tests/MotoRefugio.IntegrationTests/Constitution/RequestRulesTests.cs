using System.Net;
using MotoRefugio.IntegrationTests.Infrastructure;
using MotoRefugio.Web.Data.Entities;
using MotoRefugio.Web.Domain;
using Xunit;

namespace MotoRefugio.IntegrationTests.Constitution;

// C2 (FR-022 five-month horizon), C18 (FR-031 people) and C19 (FR-033 nights): the server refuses every request outside the
// limits, by the form's own fields and by a hand-crafted POST, says why, and writes no row.
[Trait("Category", "Constitution")]
public class RequestRulesTests(AppFactory factory) : IClassFixture<AppFactory>
{
    private static CancellationToken Ct => TestContext.Current.CancellationToken;

    private DateOnly Today => factory.Time.TodayInMadrid();

    private async Task<(FormClient Client, Account Traveller, Listing Listing)> ArrangeAsync(int maxPeople = 5, int maxNights = 7)
    {
        TestEnvironment.RequireDatabase();
        var traveller = await RequestTestSupport.AddTravellerAsync(factory);
        var (_, listing) = await RequestTestSupport.AddApprovedListingAsync(
            factory, configureListing: l => { l.MaxPeople = (short)maxPeople; l.MaxNights = (short)maxNights; });
        return (await RequestTestSupport.SignedInClientAsync(factory, traveller), traveller, listing);
    }

    private static async Task<string> AssertRefusedAsync(HttpResponseMessage response, string messagePart)
    {
        Assert.Equal(HttpStatusCode.OK, response.StatusCode);
        var html = WebUtility.HtmlDecode(await response.Content.ReadAsStringAsync(Ct));
        Assert.Contains(messagePart, html, StringComparison.Ordinal);
        return html;
    }

    private async Task AssertNothingSavedAsync(long travellerId)
        => Assert.Empty(await RequestTestSupport.RequestsOfAsync(factory, travellerId));

    [Fact]
    public async Task AnArrivalInThePast_IsRefused()
    {
        var (client, traveller, listing) = await ArrangeAsync();
        using var _c = client;

        using var response = await RequestTestSupport.PostRequestAsync(
            client, listing.Id, RequestTestSupport.Fields(Today.AddDays(-1), Today.AddDays(1)));

        await AssertRefusedAsync(response, "fecha de llegada");
        await AssertNothingSavedAsync(traveller.Id);
    }

    [Fact]
    public async Task AnArrivalToday_IsTheFirstAcceptedDay()
    {
        var (client, traveller, listing) = await ArrangeAsync();
        using var _c = client;

        using var response = await RequestTestSupport.PostRequestAsync(
            client, listing.Id, RequestTestSupport.Fields(Today, Today.AddDays(1)));

        Assert.Equal(HttpStatusCode.Redirect, response.StatusCode);
        Assert.Single(await RequestTestSupport.RequestsOfAsync(factory, traveller.Id));
    }

    [Fact]
    public async Task AnArrivalExactlyFiveMonthsAhead_IsAccepted_AndOneDayLaterIsRefused()
    {
        var (client, traveller, listing) = await ArrangeAsync();
        using var _c = client;
        var limit = Today.AddMonths(5);

        using var late = await RequestTestSupport.PostRequestAsync(
            client, listing.Id, RequestTestSupport.Fields(limit.AddDays(1), limit.AddDays(3)));
        await AssertRefusedAsync(late, "fecha de llegada");
        await AssertNothingSavedAsync(traveller.Id);

        using var onTheDay = await RequestTestSupport.PostRequestAsync(
            client, listing.Id, RequestTestSupport.Fields(limit, limit.AddDays(2)));
        Assert.Equal(HttpStatusCode.Redirect, onTheDay.StatusCode);
        Assert.Equal(limit, Assert.Single(await RequestTestSupport.RequestsOfAsync(factory, traveller.Id)).ArrivalOn);
    }

    [Theory]
    [InlineData(0, 5)]
    [InlineData(-1, 5)]
    [InlineData(6, 5)]
    [InlineData(99, 5)]
    [InlineData(3, 2)]
    [InlineData(5, 4)]
    [InlineData(2, 1)]
    public async Task PeopleBelowOneAboveFiveOrAboveTheListingMaximum_AreRefused_StatingTheMaximum(int people, int listingMax)
    {
        var (client, traveller, listing) = await ArrangeAsync(maxPeople: listingMax);
        using var _c = client;

        using var response = await RequestTestSupport.PostRequestAsync(
            client, listing.Id, RequestTestSupport.Fields(Today.AddDays(3), Today.AddDays(5), people));

        await AssertRefusedAsync(response, $"Elige entre 1 y {listingMax} personas. Este anuncio admite como máximo {listingMax}.");
        await AssertNothingSavedAsync(traveller.Id);
    }

    [Theory]
    [InlineData("abc")]
    [InlineData("")]
    [InlineData("1.5")]
    [InlineData("99999999999999999999")]
    public async Task PeopleThatIsNotAWholeNumber_IsRefused_AndNeverBecomesTheDefault(string people)
    {
        var (client, traveller, listing) = await ArrangeAsync(maxPeople: 3);
        using var _c = client;
        var fields = RequestTestSupport.Fields(Today.AddDays(3), Today.AddDays(5));
        fields.RemoveAll(f => f.Key == "People");
        fields.Add(new("People", people));

        using var response = await RequestTestSupport.PostRequestAsync(client, listing.Id, fields);

        await AssertRefusedAsync(response, "Elige entre 1 y 3 personas");
        await AssertNothingSavedAsync(traveller.Id);
    }

    [Theory]
    [InlineData(1, 1)]
    [InlineData(2, 3)]
    [InlineData(3, 3)]
    [InlineData(5, 5)]
    public async Task PeopleUpToTheListingMaximum_AreAccepted(int people, int listingMax)
    {
        var (client, traveller, listing) = await ArrangeAsync(maxPeople: listingMax);
        using var _c = client;

        using var response = await RequestTestSupport.PostRequestAsync(
            client, listing.Id, RequestTestSupport.Fields(Today.AddDays(3), Today.AddDays(5), people));

        Assert.Equal(HttpStatusCode.Redirect, response.StatusCode);
        Assert.Equal(people, Assert.Single(await RequestTestSupport.RequestsOfAsync(factory, traveller.Id)).People);
    }

    [Theory]
    [InlineData(4, 3)]
    [InlineData(2, 1)]
    [InlineData(7, 6)]
    public async Task MoreNightsThanTheHostsMaximum_AreRefused_StatingTheMaximum(int nights, int hostMax)
    {
        var (client, traveller, listing) = await ArrangeAsync(maxNights: hostMax);
        using var _c = client;

        using var response = await RequestTestSupport.PostRequestAsync(
            client, listing.Id, RequestTestSupport.Fields(Today.AddDays(3), Today.AddDays(3 + nights)));

        await AssertRefusedAsync(response, $"como máximo {hostMax} noches");
        await AssertNothingSavedAsync(traveller.Id);
    }

    [Theory]
    [InlineData(8)]
    [InlineData(30)]
    public async Task MoreThanSevenNights_AreRefused_EvenForAHostWhoAcceptsTheMaximum(int nights)
    {
        var (client, traveller, listing) = await ArrangeAsync(maxNights: 7);
        using var _c = client;

        using var response = await RequestTestSupport.PostRequestAsync(
            client, listing.Id, RequestTestSupport.Fields(Today.AddDays(3), Today.AddDays(3 + nights)));

        await AssertRefusedAsync(response, "como máximo 7 noches");
        await AssertNothingSavedAsync(traveller.Id);
    }

    [Theory]
    [InlineData(1, 1)]
    [InlineData(3, 3)]
    [InlineData(7, 7)]
    public async Task NightsUpToTheHostsMaximum_AreAccepted(int nights, int hostMax)
    {
        var (client, traveller, listing) = await ArrangeAsync(maxNights: hostMax);
        using var _c = client;

        using var response = await RequestTestSupport.PostRequestAsync(
            client, listing.Id, RequestTestSupport.Fields(Today.AddDays(3), Today.AddDays(3 + nights)));

        Assert.Equal(HttpStatusCode.Redirect, response.StatusCode);
        var saved = Assert.Single(await RequestTestSupport.RequestsOfAsync(factory, traveller.Id));
        Assert.Equal(nights, saved.DepartureOn.DayNumber - saved.ArrivalOn.DayNumber);
    }

    [Theory]
    [InlineData(0)]
    [InlineData(-2)]
    public async Task ADepartureOnOrBeforeTheArrival_IsRefused(int nights)
    {
        var (client, traveller, listing) = await ArrangeAsync();
        using var _c = client;

        using var response = await RequestTestSupport.PostRequestAsync(
            client, listing.Id, RequestTestSupport.Fields(Today.AddDays(5), Today.AddDays(5 + nights)));

        await AssertRefusedAsync(response, "La salida tiene que ser posterior");
        await AssertNothingSavedAsync(traveller.Id);
    }

    [Fact]
    public void TheRules_HoldTheCapsOfSevenNightsAndFivePeople_EvenIfAListingSomehowAllowedMore()
    {
        var limits = new RequestLimits(ListingMaxNights: 14, ListingMaxPeople: 9);
        var today = new DateOnly(2027, 1, 15);

        var eightNights = RequestRules.Validate(new RequestInput(today, today.AddDays(8), 1), limits, today);
        var sixPeople = RequestRules.Validate(new RequestInput(today, today.AddDays(2), 6), limits, today);
        var sevenNights = RequestRules.Validate(new RequestInput(today, today.AddDays(7), 5), limits, today);

        Assert.Equal([RequestFields.Nights], eightNights.Invalid);
        Assert.Equal([RequestFields.People], sixPeople.Invalid);
        Assert.True(sevenNights.IsValid);
        Assert.Equal(7, RequestRules.EffectiveMaxNights(14));
        Assert.Equal(5, RequestRules.EffectiveMaxPeople(9));
    }
}

// The horizon counts from today's date in Madrid. The clock only moves forward, so this has its own host and database.
[Trait("Category", "Constitution")]
public class RequestHorizonClockTests(AppFactory factory) : IClassFixture<AppFactory>
{
    private static CancellationToken Ct => TestContext.Current.CancellationToken;

    [Fact]
    public async Task TheHorizon_CountsFromTheMadridDate_NotTheUtcDate()
    {
        TestEnvironment.RequireDatabase();
        var traveller = await RequestTestSupport.AddTravellerAsync(factory);
        var (_, listing) = await RequestTestSupport.AddApprovedListingAsync(factory);
        using var client = await RequestTestSupport.SignedInClientAsync(factory, traveller);
        // 23:30 UTC in January is already the next day in Madrid.
        factory.Time.SetUtcNow(new DateTimeOffset(2027, 1, 15, 23, 30, 0, TimeSpan.Zero));
        var madridToday = factory.Time.TodayInMadrid();
        Assert.Equal(new DateOnly(2027, 1, 16), madridToday);

        using var yesterdayInMadrid = await RequestTestSupport.PostRequestAsync(
            client, listing.Id, RequestTestSupport.Fields(new DateOnly(2027, 1, 15), new DateOnly(2027, 1, 17)));
        Assert.Equal(HttpStatusCode.OK, yesterdayInMadrid.StatusCode);
        Assert.Empty(await RequestTestSupport.RequestsOfAsync(factory, traveller.Id));

        var limit = madridToday.AddMonths(5);
        using var lastDay = await RequestTestSupport.PostRequestAsync(client, listing.Id, RequestTestSupport.Fields(limit, limit.AddDays(2)));
        using var dayAfter = await RequestTestSupport.PostRequestAsync(
            client, listing.Id, RequestTestSupport.Fields(limit.AddDays(1), limit.AddDays(3)));
        Assert.Equal(HttpStatusCode.Redirect, lastDay.StatusCode);
        Assert.Equal(HttpStatusCode.OK, dayAfter.StatusCode);
        Assert.Single(await RequestTestSupport.RequestsOfAsync(factory, traveller.Id));
    }
}
