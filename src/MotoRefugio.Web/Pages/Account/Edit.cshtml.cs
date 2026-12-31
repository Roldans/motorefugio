using System.Globalization;
using Microsoft.AspNetCore.Authorization;
using Microsoft.AspNetCore.Mvc;
using Microsoft.AspNetCore.Mvc.RazorPages;
using Microsoft.EntityFrameworkCore;
using MotoRefugio.Web.Accounts;
using MotoRefugio.Web.Auth;
using MotoRefugio.Web.Data;
using AccountRow = MotoRefugio.Web.Data.Entities.Account;

namespace MotoRefugio.Web.Pages.Account;

[Authorize]
public sealed class EditModel(AppDbContext db, SignupService accounts) : PageModel
{
    [BindProperty]
    public string? Pseudonym { get; set; }

    [BindProperty]
    public List<string> Languages { get; set; } = [];

    [BindProperty]
    public string? InterfaceLanguage { get; set; }

    [BindProperty]
    public string? Bike { get; set; }

    public bool IsTraveller { get; private set; }

    public HashSet<string> Errors { get; } = new(StringComparer.Ordinal);

    public string Language => CultureInfo.CurrentUICulture.TwoLetterISOLanguageName;

    public async Task<IActionResult> OnGetAsync(CancellationToken ct)
    {
        Response.Headers.CacheControl = "no-store";
        if (AuthClaims.GetAccountId(User) is not { } id)
        {
            return Forbid();
        }

        var account = await db.Set<AccountRow>().AsNoTracking().FirstOrDefaultAsync(a => a.Id == id, ct);
        if (account is null)
        {
            return Forbid();
        }

        Pseudonym = account.Pseudonym;
        Languages = [.. account.Languages];
        InterfaceLanguage = account.InterfaceLanguage;
        Bike = account.Bike;
        IsTraveller = account.IsTraveller;
        return Page();
    }

    public async Task<IActionResult> OnPostAsync(CancellationToken ct)
    {
        Response.Headers.CacheControl = "no-store";
        if (AuthClaims.GetAccountId(User) is not { } id)
        {
            return Forbid();
        }

        var result = await accounts.UpdateProfileAsync(id, Pseudonym, Languages, InterfaceLanguage, Bike, ct);
        switch (result.Outcome)
        {
            case AccountOutcome.Saved when result.Account is { } account:
                return Redirect($"/{account.InterfaceLanguage}/account/");
            case AccountOutcome.PseudonymTaken:
                Errors.Add(AccountFields.Pseudonym);
                break;
            case AccountOutcome.NotFound:
                return Forbid();
            default:
                Errors.UnionWith(result.Errors);
                break;
        }

        IsTraveller = await db.Set<AccountRow>().AsNoTracking().AnyAsync(a => a.Id == id && a.IsTraveller, ct);
        ModelState.Clear();
        return Page();
    }
}
