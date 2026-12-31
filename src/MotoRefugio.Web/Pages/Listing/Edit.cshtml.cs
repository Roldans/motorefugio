using Microsoft.AspNetCore.Authorization;
using Microsoft.AspNetCore.Mvc;
using Microsoft.EntityFrameworkCore;
using MotoRefugio.Web.Auth;
using MotoRefugio.Web.Data;
using MotoRefugio.Web.Listings;
using ListingRow = MotoRefugio.Web.Data.Entities.Listing;

namespace MotoRefugio.Web.Pages.Listing;

[Authorize]
public sealed class EditModel(AppDbContext db, ListingService listings) : ListingFormModel(db)
{
    private readonly AppDbContext _db = db;

    public async Task<IActionResult> OnGetAsync(CancellationToken ct)
    {
        Response.Headers.CacheControl = "no-store";
        if (AuthClaims.GetAccountId(User) is not { } id)
        {
            return Forbid();
        }

        var listing = await _db.Set<ListingRow>().AsNoTracking().FirstOrDefaultAsync(l => l.HostId == id, ct);
        if (listing is null)
        {
            return Redirect($"/{Language}/listing/new/");
        }

        Fill(listing);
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

        var result = await listings.UpdateAsync(id, ToInput(), ct);
        switch (result.Outcome)
        {
            case ListingOutcome.Saved:
                return Redirect(AccountUrl);
            case ListingOutcome.NotFound:
                return Redirect($"/{Language}/listing/new/");
            default:
                AddErrors(result.Errors);
                await LoadRegionsAsync(ct);
                return Page();
        }
    }
}
