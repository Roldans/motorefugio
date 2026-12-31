using System.Globalization;
using Microsoft.AspNetCore.Authorization;
using Microsoft.AspNetCore.Mvc;
using Microsoft.AspNetCore.Mvc.RazorPages;
using MotoRefugio.Web.Auth;
using MotoRefugio.Web.Listings;

namespace MotoRefugio.Web.Pages.Listing;

[Authorize]
public sealed class ResumeModel(ListingService listings) : PageModel
{
    private static string AccountUrl => $"/{CultureInfo.CurrentUICulture.TwoLetterISOLanguageName}/account/";

    public IActionResult OnGet() => Redirect(AccountUrl);

    public async Task<IActionResult> OnPostAsync(CancellationToken ct)
    {
        if (AuthClaims.GetAccountId(User) is not { } id)
        {
            return Forbid();
        }

        await listings.ResumeAsync(id, ct);
        return Redirect(AccountUrl);
    }
}
