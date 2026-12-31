using Microsoft.AspNetCore.Authorization;
using Microsoft.AspNetCore.Mvc;
using Microsoft.EntityFrameworkCore;
using MotoRefugio.Web.Auth;
using MotoRefugio.Web.Data;
using MotoRefugio.Web.Listings;
using ListingRow = MotoRefugio.Web.Data.Entities.Listing;

namespace MotoRefugio.Web.Pages.Listing;

[Authorize]
public sealed class NewModel(AppDbContext db, ListingService listings) : ListingFormModel(db)
{
    private readonly AppDbContext _db = db;

    [BindProperty]
    public bool Consent { get; set; }

    public async Task<IActionResult> OnGetAsync(CancellationToken ct)
    {
        Response.Headers.CacheControl = "no-store";
        if (AuthClaims.GetAccountId(User) is not { } id)
        {
            return Forbid();
        }

        if (await _db.Set<ListingRow>().AsNoTracking().AnyAsync(l => l.HostId == id, ct))
        {
            return Redirect($"/{Language}/listing/edit/");
        }

        await LoadRegionsAsync(ct);
        return Page();
    }

    public async Task<IActionResult> OnPostAsync(CancellationToken ct)
    {
        Response.Headers.CacheControl = "no-store";
        if (AuthClaims.GetAccountId(User) is not { } id)
        {
            return Forbid();
        }

        var result = await listings.CreateAsync(id, ToInput(), Consent, ct);
        switch (result.Outcome)
        {
            case ListingOutcome.Saved:
                return Redirect(AccountUrl);
            case ListingOutcome.AlreadyHasListing:
                return Redirect($"/{Language}/listing/edit/");
            case ListingOutcome.NotFound:
                return Forbid();
            case ListingOutcome.Unavailable:
                return StatusCode(StatusCodes.Status503ServiceUnavailable);
            default:
                AddErrors(result.Errors);
                await LoadRegionsAsync(ct);
                return Page();
        }
    }
}
