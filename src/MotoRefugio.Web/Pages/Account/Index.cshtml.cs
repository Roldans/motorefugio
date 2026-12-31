using System.Globalization;
using Microsoft.AspNetCore.Authorization;
using Microsoft.AspNetCore.Mvc;
using Microsoft.AspNetCore.Mvc.RazorPages;
using Microsoft.EntityFrameworkCore;
using MotoRefugio.Web.Auth;
using MotoRefugio.Web.Data;
using MotoRefugio.Web.Data.Entities;
using AccountRow = MotoRefugio.Web.Data.Entities.Account;
using CityRow = MotoRefugio.Web.Data.Entities.City;
using ListingRow = MotoRefugio.Web.Data.Entities.Listing;

namespace MotoRefugio.Web.Pages.Account;

public sealed record RequestRow(string Counterpart, DateOnly ArrivalOn, DateOnly DepartureOn, int People, string State);

public sealed record StayRow(string Counterpart, DateOnly ArrivalOn, DateOnly DepartureOn);

[Authorize]
public sealed class IndexModel(AppDbContext db) : PageModel
{
    public string Language => CultureInfo.CurrentUICulture.TwoLetterISOLanguageName;

    public AccountRow? Account { get; private set; }

    public ListingRow? Listing { get; private set; }

    public string? ListingCity { get; private set; }

    public IReadOnlyList<RequestRow> Sent { get; private set; } = [];

    public IReadOnlyList<RequestRow> Received { get; private set; } = [];

    public IReadOnlyList<StayRow> Stays { get; private set; } = [];

    public async Task<IActionResult> OnGetAsync(CancellationToken ct)
    {
        Response.Headers.CacheControl = "no-store";
        if (AuthClaims.GetAccountId(User) is not { } id)
        {
            return Forbid();
        }

        Account = await db.Set<AccountRow>().AsNoTracking().FirstOrDefaultAsync(a => a.Id == id, ct);
        if (Account is null)
        {
            return Forbid();
        }

        Listing = await db.Set<ListingRow>().AsNoTracking().FirstOrDefaultAsync(l => l.HostId == id, ct);
        if (Listing is not null)
        {
            ListingCity = await db.Set<CityRow>().AsNoTracking()
                .Where(c => c.Id == Listing.CityId).Select(c => c.Name).FirstOrDefaultAsync(ct);
        }

        await LoadRequestsAsync(id, ct);
        return Page();
    }

    // Pseudonym, dates, people and state only; never an email address (FR-027).
    private async Task LoadRequestsAsync(long id, CancellationToken ct)
    {
        var accounts = db.Set<AccountRow>().AsNoTracking();
        var requests = db.Set<ContactRequest>().AsNoTracking();
        Sent = await requests.Where(r => r.TravellerId == id)
            .Join(accounts, r => r.HostId, a => a.Id, (r, a) => new { r.SentAt, Row = new RequestRow(a.Pseudonym, r.ArrivalOn, r.DepartureOn, r.People, r.State) })
            .OrderByDescending(x => x.SentAt).Select(x => x.Row).ToListAsync(ct);
        Received = await requests.Where(r => r.HostId == id)
            .Join(accounts, r => r.TravellerId, a => a.Id, (r, a) => new { r.SentAt, Row = new RequestRow(a.Pseudonym, r.ArrivalOn, r.DepartureOn, r.People, r.State) })
            .OrderByDescending(x => x.SentAt).Select(x => x.Row).ToListAsync(ct);
        var stays = db.Set<StayRecord>().AsNoTracking();
        var asHost = await stays.Where(s => s.HostId == id)
            .Join(accounts, s => s.TravellerId, a => a.Id, (s, a) => new StayRow(a.Pseudonym, s.ArrivalOn, s.DepartureOn)).ToListAsync(ct);
        var asTraveller = await stays.Where(s => s.TravellerId == id)
            .Join(accounts, s => s.HostId, a => a.Id, (s, a) => new StayRow(a.Pseudonym, s.ArrivalOn, s.DepartureOn)).ToListAsync(ct);
        Stays = [.. asHost.Concat(asTraveller).OrderBy(s => s.ArrivalOn)];
    }
}
