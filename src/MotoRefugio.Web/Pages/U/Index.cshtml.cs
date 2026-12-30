using System.Globalization;
using Microsoft.AspNetCore.Mvc;
using Microsoft.AspNetCore.Mvc.RazorPages;
using Microsoft.EntityFrameworkCore;
using MotoRefugio.Web.Auth;
using MotoRefugio.Web.Data;
using AccountRow = MotoRefugio.Web.Data.Entities.Account;
using MotoRefugio.Web.Mail;
using MotoRefugio.Web.Web;

namespace MotoRefugio.Web.Pages.U;

// No sign-in, no session and no activity: the protected value is the only proof (FR-055 exception).
// The POST is the RFC 8058 one-click form that mail clients send, so it carries no antiforgery token.
[IgnoreAntiforgeryToken]
[NotActivity]
public sealed class IndexModel(AppDbContext db, UnsubscribeTokens tokens) : PageModel
{
    public string Language { get; private set; } = SupportedLanguages.Default;

    public bool Valid { get; private set; }

    public async Task<IActionResult> OnGetAsync(string token, CancellationToken ct)
    {
        Response.Headers.CacheControl = "no-store";
        Response.Headers.Append("Vary", "Accept-Language");

        var language = await OptOutAsync(token, ct);
        Valid = language is not null;
        Language = language ?? SupportedLanguages.Pick(Request.Headers.AcceptLanguage.ToString());
        var culture = CultureInfo.GetCultureInfo(Language);
        CultureInfo.CurrentCulture = culture;
        CultureInfo.CurrentUICulture = culture;
        return Page();
    }

    // Mail scanners send HEAD; without this handler Razor Pages would run OnGet and set the opt-out.
    public IActionResult OnHead()
    {
        Response.Headers.CacheControl = "no-store";
        return new EmptyResult();
    }

    public async Task<IActionResult> OnPostAsync(string token, CancellationToken ct)
    {
        Response.Headers.CacheControl = "no-store";
        return await OptOutAsync(token, ct) is null ? BadRequest() : new EmptyResult();
    }

    // Returns the account's interface language, or null when the token is not valid or the account is gone.
    private async Task<string?> OptOutAsync(string? token, CancellationToken ct)
    {
        if (tokens.Unprotect(token) is not { } publicId)
        {
            return null;
        }

        var account = db.Set<AccountRow>().Where(a => a.PublicId == publicId);
        // Update first (conditional, so a repeat writes nothing), then read the language to answer in.
        await account.Where(a => !a.NotificationsOptOut)
            .ExecuteUpdateAsync(set => set.SetProperty(a => a.NotificationsOptOut, true), ct);
        return await account.Select(a => a.InterfaceLanguage).FirstOrDefaultAsync(ct);
    }
}
