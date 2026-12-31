using System.Globalization;
using Microsoft.AspNetCore.Mvc;
using Microsoft.AspNetCore.Mvc.RazorPages;
using MotoRefugio.Web.Listings;

namespace MotoRefugio.Web.Areas.Moderation.Pages.Listings;

public sealed class ApproveModel(ListingModerationService moderation) : PageModel
{
    private static string PendingUrl => $"/{CultureInfo.CurrentUICulture.TwoLetterISOLanguageName}/mod/listings/pending/";

    public IActionResult OnGet() => Redirect(PendingUrl);

    public async Task<IActionResult> OnPostAsync(long id, string? reviewToken, CancellationToken ct)
        => await moderation.ApproveAsync(id, reviewToken, ct) switch
        {
            ModerationOutcome.NotFound => NotFound(),
            ModerationOutcome.NotPending => Redirect(PendingUrl + "?notice=already-decided"),
            ModerationOutcome.Changed => Redirect(PendingUrl + "?notice=changed"),
            _ => Redirect(PendingUrl),
        };
}
