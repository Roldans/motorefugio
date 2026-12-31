using Microsoft.AspNetCore.Mvc;
using MotoRefugio.Web.Data;
using MotoRefugio.Web.Listings;

namespace MotoRefugio.Web.Areas.Moderation.Pages.Listings;

public sealed class RejectModel(AppDbContext db, ListingModerationService moderation) : PendingQueueModel(db)
{
    public IActionResult OnGet() => Redirect(PendingUrl);

    public async Task<IActionResult> OnPostAsync(long id, string? reason, string? reviewToken, CancellationToken ct)
    {
        var outcome = await moderation.RejectAsync(id, reason, reviewToken, ct);
        switch (outcome)
        {
            case ModerationOutcome.ReasonRequired:
            case ModerationOutcome.ReasonTooLong:
                ReasonErrorFor = id;
                ReasonTooLong = outcome == ModerationOutcome.ReasonTooLong;
                await LoadAsync(ct);
                Response.StatusCode = StatusCodes.Status400BadRequest;
                return Page();
            case ModerationOutcome.NotFound:
                return NotFound();
            default:
                return Redirect(PendingUrlWithNotice(outcome));
        }
    }
}
