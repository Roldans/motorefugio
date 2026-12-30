using System.Globalization;
using Microsoft.AspNetCore.Mvc;
using Microsoft.AspNetCore.Mvc.RazorPages;
using MotoRefugio.Web.Auth;
using MotoRefugio.Web.Data.Entities;
using MotoRefugio.Web.Web;

namespace MotoRefugio.Web.Pages.S;

public sealed class TokenModel(
    SignInLinkService links, SessionService sessions, ActivityTracker activity, PendingSignup pending) : PageModel
{
    public string Language { get; private set; } = SupportedLanguages.Default;

    public string? Next { get; private set; }

    public async Task<IActionResult> OnGetAsync(string token, CancellationToken ct)
    {
        Response.Headers.CacheControl = "no-store";
        Response.Headers.Append("Vary", "Accept-Language");

        var result = await links.ConsumeAsync(token, ct);
        if (result.Succeeded)
        {
            if (result.Account is { } account)
            {
                await sessions.SignInAsync(HttpContext, account, result.Kind ?? SignInKinds.Magic);
                await activity.RecordAsync(account.Id, ct);
                return LocalRedirect(result.TargetPath ?? TargetPaths.Home(account.InterfaceLanguage));
            }

            if (result.PendingEmail is { } email && result.TargetPath is { } signup)
            {
                return LocalRedirect(signup + "?p=" + Uri.EscapeDataString(pending.Protect(email)));
            }
        }

        Language = SupportedLanguages.Pick(Request.Headers.AcceptLanguage.ToString());
        var culture = CultureInfo.GetCultureInfo(Language);
        CultureInfo.CurrentCulture = culture;
        CultureInfo.CurrentUICulture = culture;
        Next = result.TargetPath;
        return Page();
    }
}
