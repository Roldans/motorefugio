using System.Globalization;
using Microsoft.AspNetCore.Authorization;
using Microsoft.AspNetCore.Mvc;
using Microsoft.AspNetCore.Mvc.ModelBinding;
using Microsoft.AspNetCore.Mvc.RazorPages;
using Microsoft.EntityFrameworkCore;
using MotoRefugio.Web.Auth;
using MotoRefugio.Web.Data;
using MotoRefugio.Web.Data.Entities;
using MotoRefugio.Web.Domain;
using MotoRefugio.Web.Requests;
using AccountRow = MotoRefugio.Web.Data.Entities.Account;
using ListingRow = MotoRefugio.Web.Data.Entities.Listing;

namespace MotoRefugio.Web.Pages.Requests;

public sealed record RequestTarget(long ListingId, string HostPseudonym, int MaxNights, int MaxPeople);

/// <summary>The request form. The traveller id comes from the session and the host from the listing; neither is a form field.</summary>
[Authorize]
public sealed class NewModel(AppDbContext db, RequestService requests, TimeProvider time) : PageModel
{
    public const string DateFormat = "yyyy-MM-dd";

    [BindProperty]
    public string? Arrival { get; set; }

    [BindProperty]
    public string? Departure { get; set; }

    [BindProperty]
    public int People { get; set; } = 1;

    [BindProperty]
    public string? Message { get; set; }

    public RequestTarget? Target { get; private set; }

    public bool NotTraveller { get; private set; }

    public bool PendingLimit { get; private set; }

    public HashSet<string> Errors { get; } = new(StringComparer.Ordinal);

    public string Language => CultureInfo.CurrentUICulture.TwoLetterISOLanguageName;

    public string MinDate => time.TodayInMadrid().ToString(DateFormat, CultureInfo.InvariantCulture);

    public string MaxDate => time.TodayInMadrid().AddMonths(RequestRules.MaxMonthsAhead).ToString(DateFormat, CultureInfo.InvariantCulture);

    public async Task<IActionResult> OnGetAsync(long listingId, CancellationToken ct)
    {
        Response.Headers.CacheControl = "no-store";
        if (AuthClaims.GetAccountId(User) is not { } id)
        {
            return Forbid();
        }

        if (!await db.Set<AccountRow>().AsNoTracking().AnyAsync(a => a.Id == id && a.IsTraveller, ct))
        {
            NotTraveller = true;
            Response.StatusCode = StatusCodes.Status403Forbidden;
            return Page();
        }

        Target = await LoadTargetAsync(id, listingId, ct);
        if (Target is null)
        {
            Response.StatusCode = StatusCodes.Status404NotFound;
        }

        return Page();
    }

    public async Task<IActionResult> OnPostAsync(long listingId, CancellationToken ct)
    {
        Response.Headers.CacheControl = "no-store";
        if (AuthClaims.GetAccountId(User) is not { } id)
        {
            return Forbid();
        }

        var arrival = ParseDate(Arrival);
        var departure = ParseDate(Departure);
        // An unreadable date cannot reach the rules; a placeholder pair keeps them from adding a second message for the same field.
        // A people value that is not a whole number never becomes the default of 1: it goes on as 0 and is refused.
        var people = ModelState.GetFieldValidationState(nameof(People)) == ModelValidationState.Invalid ? 0 : People;
        var input = new RequestInput(arrival ?? DateOnly.MinValue, departure ?? DateOnly.MinValue, people);
        var result = await requests.SendAsync(id, listingId, input, Message, ct);
        switch (result.Outcome)
        {
            case RequestOutcome.Sent:
                return Redirect($"/{Language}/account/");
            case RequestOutcome.NotTraveller:
                NotTraveller = true;
                Response.StatusCode = StatusCodes.Status403Forbidden;
                return Page();
            case RequestOutcome.Unavailable:
                Response.StatusCode = StatusCodes.Status404NotFound;
                return Page();
        }

        PendingLimit = result.Outcome == RequestOutcome.PendingLimit;
        Errors.UnionWith(result.Invalid);
        if (arrival is null || departure is null)
        {
            Errors.Remove(RequestFields.Departure);
            Errors.Remove(RequestFields.Nights);
        }

        if (arrival is null)
        {
            Errors.Add(RequestFields.Arrival);
        }

        if (departure is null)
        {
            Errors.Add(RequestFields.Departure);
        }

        Target = new RequestTarget(
            listingId, await HostPseudonymAsync(listingId, ct) ?? string.Empty, result.MaxNights, result.MaxPeople);
        ModelState.Clear();
        return Page();
    }

    private static DateOnly? ParseDate(string? raw)
        => DateOnly.TryParseExact(raw?.Trim(), DateFormat, CultureInfo.InvariantCulture, DateTimeStyles.None, out var date) ? date : null;

    private async Task<string?> HostPseudonymAsync(long listingId, CancellationToken ct)
        => await db.Set<ListingRow>().AsNoTracking().Where(l => l.Id == listingId)
            .Join(db.Set<AccountRow>().AsNoTracking(), l => l.HostId, a => a.Id, (l, a) => a.Pseudonym)
            .FirstOrDefaultAsync(ct);

    private async Task<RequestTarget?> LoadTargetAsync(long travellerId, long listingId, CancellationToken ct)
    {
        var row = await db.Set<ListingRow>().AsNoTracking()
            .Where(l => l.Id == listingId && l.Status == ListingStatuses.Approved && l.HostId != travellerId)
            .Join(db.Set<AccountRow>().AsNoTracking(), l => l.HostId, a => a.Id,
                (l, a) => new { l.Id, l.HostId, a.Pseudonym, l.MaxNights, l.MaxPeople })
            .FirstOrDefaultAsync(ct);
        if (row is null || await db.Set<Block>().AnyAsync(b => b.BlockerId == row.HostId && b.BlockedId == travellerId, ct))
        {
            return null;
        }

        return new RequestTarget(
            row.Id, row.Pseudonym, RequestRules.EffectiveMaxNights(row.MaxNights), RequestRules.EffectiveMaxPeople(row.MaxPeople));
    }
}
