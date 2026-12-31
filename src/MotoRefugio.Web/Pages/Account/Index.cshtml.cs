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
public sealed class IndexModel(AppDbContext db) : PageModel
{
    public string Language => CultureInfo.CurrentUICulture.TwoLetterISOLanguageName;

    public AccountRow? Account { get; private set; }

    public async Task<IActionResult> OnGetAsync(CancellationToken ct)
    {
        Response.Headers.CacheControl = "no-store";
        if (AuthClaims.GetAccountId(User) is not { } id)
        {
            return Forbid();
        }

        Account = await db.Set<AccountRow>().AsNoTracking().FirstOrDefaultAsync(a => a.Id == id, ct);
        return Account is null ? Forbid() : Page();
    }
}
