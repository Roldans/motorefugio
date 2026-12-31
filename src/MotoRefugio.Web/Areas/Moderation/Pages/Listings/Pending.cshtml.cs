using Microsoft.AspNetCore.Mvc;
using MotoRefugio.Web.Data;

namespace MotoRefugio.Web.Areas.Moderation.Pages.Listings;

public sealed class PendingModel(AppDbContext db) : PendingQueueModel(db)
{
    public async Task<IActionResult> OnGetAsync(string? notice, CancellationToken ct)
    {
        NoticeKey = notice switch
        {
            "already-decided" => "ModerationNotPending",
            "changed" => "ModerationListingChanged",
            _ => null,
        };
        await LoadAsync(ct);
        return Page();
    }
}
