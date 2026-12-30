using System.Globalization;
using Microsoft.AspNetCore.Authorization;
using Microsoft.AspNetCore.Mvc;
using Microsoft.AspNetCore.Mvc.RazorPages;
using Microsoft.EntityFrameworkCore;
using MotoRefugio.Web.Auth;
using MotoRefugio.Web.Data;
using AccountRow = MotoRefugio.Web.Data.Entities.Account;

namespace MotoRefugio.Web.Pages.Account;

[Authorize]
public sealed class NotificationsModel(AppDbContext db) : PageModel
{
    public string Language => CultureInfo.CurrentUICulture.TwoLetterISOLanguageName;

    public bool OptOut { get; private set; }

    public async Task<IActionResult> OnGetAsync(CancellationToken ct)
    {
        Response.Headers.CacheControl = "no-store";
        if (AuthClaims.GetAccountId(User) is not { } id)
        {
            return Forbid();
        }

        OptOut = await db.Set<AccountRow>().AsNoTracking().Where(a => a.Id == id)
            .Select(a => a.NotificationsOptOut).FirstOrDefaultAsync(ct);
        return Page();
    }

    public async Task<IActionResult> OnPostAsync(bool? optOut, CancellationToken ct)
    {
        Response.Headers.CacheControl = "no-store";
        if (AuthClaims.GetAccountId(User) is not { } id)
        {
            return Forbid();
        }

        if (optOut is null)
        {
            return BadRequest();
        }

        await db.Set<AccountRow>().Where(a => a.Id == id)
            .ExecuteUpdateAsync(set => set.SetProperty(a => a.NotificationsOptOut, optOut.Value), ct);
        return Redirect($"/{Language}/account/notifications/");
    }
}
