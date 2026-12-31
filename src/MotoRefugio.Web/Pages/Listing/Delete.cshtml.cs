using System.Globalization;
using Microsoft.AspNetCore.Authorization;
using Microsoft.AspNetCore.Mvc;
using Microsoft.AspNetCore.Mvc.RazorPages;
using MotoRefugio.Web.Auth;
using MotoRefugio.Web.Listings;

namespace MotoRefugio.Web.Pages.Listing;

[Authorize]
public sealed class DeleteModel(ListingService listings) : PageModel
{
    public string Language => CultureInfo.CurrentUICulture.TwoLetterISOLanguageName;

    public void OnGet() => Response.Headers.CacheControl = "no-store";

    // T072 and T078 extend this handler: decline the pending requests of the listing with E08 and free the slots.
    public async Task<IActionResult> OnPostAsync(CancellationToken ct)
    {
        if (AuthClaims.GetAccountId(User) is not { } id)
        {
            return Forbid();
        }

        await listings.DeleteAsync(id, ct);
        return Redirect($"/{Language}/account/");
    }
}
