using System.Globalization;
using Microsoft.AspNetCore.Authorization;
using Microsoft.AspNetCore.Mvc;
using Microsoft.AspNetCore.Mvc.RazorPages;
using Microsoft.EntityFrameworkCore;
using MotoRefugio.Web.Auth;
using MotoRefugio.Web.Data;
using AccountRow = MotoRefugio.Web.Data.Entities.Account;
using CityRow = MotoRefugio.Web.Data.Entities.City;
using ListingRow = MotoRefugio.Web.Data.Entities.Listing;

namespace MotoRefugio.Web.Pages.Account;

[Authorize]
public sealed class IndexModel(AppDbContext db) : PageModel
{
    public string Language => CultureInfo.CurrentUICulture.TwoLetterISOLanguageName;

    public AccountRow? Account { get; private set; }

    public ListingRow? Listing { get; private set; }

    public string? ListingCity { get; private set; }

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

        return Page();
    }
}
