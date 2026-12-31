using Microsoft.AspNetCore.Mvc;
using Microsoft.AspNetCore.Mvc.RazorPages;
using Microsoft.EntityFrameworkCore;
using MotoRefugio.Web.Data;
using MotoRefugio.Web.Data.Entities;

namespace MotoRefugio.Web.Areas.Moderation.Pages.Users;

public sealed record ConsentRow(string Kind, string Document, string Version, DateTimeOffset AcceptedAt);

/// <summary>What one account accepted and when. Shows the pseudonym only, never the email address.</summary>
public sealed class ConsentsModel(AppDbContext db) : PageModel
{
    public string Pseudonym { get; private set; } = string.Empty;

    public IReadOnlyList<ConsentRow> Rows { get; private set; } = [];

    public async Task<IActionResult> OnGetAsync(string pseudonym, CancellationToken ct)
    {
        Response.Headers.CacheControl = "no-store";
        var lowered = pseudonym.ToLowerInvariant();
        var account = await db.Set<Account>().AsNoTracking()
            .Where(a => a.Pseudonym.ToLower() == lowered)
            .Select(a => new { a.Id, a.Pseudonym })
            .FirstOrDefaultAsync(ct);
        if (account is null)
        {
            return NotFound();
        }

        Pseudonym = account.Pseudonym;
        Rows = await (
            from c in db.Set<ConsentRecord>().AsNoTracking()
            where c.AccountId == account.Id
            join v in db.Set<LegalTextVersion>().AsNoTracking() on c.LegalTextVersionId equals v.Id into versions
            from v in versions.DefaultIfEmpty()
            orderby c.AcceptedAt, c.Id
            select new ConsentRow(c.Kind, v == null ? string.Empty : v.Document, v == null ? string.Empty : v.Version, c.AcceptedAt))
            .ToListAsync(ct);
        return Page();
    }
}
