using System.Globalization;
using Microsoft.EntityFrameworkCore;
using MotoRefugio.Web.Data.Entities;
using Xunit;

namespace MotoRefugio.IntegrationTests.Infrastructure;

// Synthetic travellers, hosts, listings and form fields for the request tests. Everything is generated at runtime.
public static class RequestTestSupport
{
    // Any page with an antiforgery token works: the token is tied to the session cookie, not to the page.
    public const string TokenPage = "/es/account/edit/";

    private static CancellationToken Ct => TestContext.Current.CancellationToken;

    public static string FormUrl(long listingId, string language = "es")
        => $"/{language}/listings/{listingId.ToString(CultureInfo.InvariantCulture)}/request/";

    public static string Iso(DateOnly date) => date.ToString("yyyy-MM-dd", CultureInfo.InvariantCulture);

    public static string Bike() => "Synthetic Bike " + Synthetic.Pseudonym();

    public static async Task<Account> AddTravellerAsync(AppFactory factory, Action<AccountBuilder>? configure = null)
        => await AuthTestSupport.AddAccountAsync(factory, b =>
        {
            b.AsTraveller(Bike());
            configure?.Invoke(b);
        });

    public static async Task<(Account Host, Listing Listing)> AddApprovedListingAsync(
        AppFactory factory, Action<AccountBuilder>? configureHost = null, Action<Listing>? configureListing = null)
    {
        var city = await ListingTestSupport.AddCityAsync(factory);
        var host = await AuthTestSupport.AddAccountAsync(factory, configureHost);
        var listing = ListingTestSupport.NewListing(host.Id, city.Id, l =>
        {
            l.Status = ListingStatuses.Approved;
            configureListing?.Invoke(l);
        });
        await ListingTestSupport.InsertAsync(factory, listing);
        return (host, listing);
    }

    public static async Task<FormClient> SignedInClientAsync(AppFactory factory, Account account)
    {
        var client = factory.CreateFormClient();
        using var response = await AuthTestSupport.SignInAsync(factory, client, account);
        Assert.NotNull(AuthTestSupport.SessionCookie(response));
        return client;
    }

    public static List<KeyValuePair<string, string>> Fields(
        DateOnly arrival, DateOnly departure, int people = 1, string? message = "We ride in on a quiet evening.")
    {
        var fields = new List<KeyValuePair<string, string>>
        {
            new("Arrival", Iso(arrival)),
            new("Departure", Iso(departure)),
            new("People", people.ToString(CultureInfo.InvariantCulture)),
        };
        if (message is not null)
        {
            fields.Add(new("Message", message));
        }

        return fields;
    }

    // Posts straight to the form's URL with a token taken from another page, so it also works when the form page itself refuses.
    public static Task<HttpResponseMessage> PostRequestAsync(
        FormClient client, long listingId, List<KeyValuePair<string, string>> fields)
        => client.PostFormAsync(TokenPage, fields, FormUrl(listingId), Ct);

    public static async Task SetSwitchAsync(AppFactory factory, bool open)
    {
        await using var db = factory.CreateDbContext();
        await db.Set<SiteSetting>().Where(s => s.Id == SiteSetting.SingleRowId)
            .ExecuteUpdateAsync(u => u.SetProperty(s => s.TravellerRegistrationOpen, open), Ct);
    }

    public static async Task<List<ContactRequest>> RequestsOfAsync(AppFactory factory, long travellerId)
    {
        await using var db = factory.CreateDbContext();
        return await db.Set<ContactRequest>().AsNoTracking().Where(r => r.TravellerId == travellerId).OrderBy(r => r.Id).ToListAsync(Ct);
    }

    public static async Task<int> CountRequestsAsync(AppFactory factory)
    {
        await using var db = factory.CreateDbContext();
        return await db.Set<ContactRequest>().CountAsync(Ct);
    }
}
