using System.Globalization;
using Microsoft.AspNetCore.Mvc;
using Microsoft.AspNetCore.Mvc.RazorPages;
using MotoRefugio.Web.Auth;

namespace MotoRefugio.Web.Pages.SignIn;

public sealed class SignOutEverywhereModel(SessionService sessions) : PageModel
{
    public string Language => CultureInfo.CurrentUICulture.TwoLetterISOLanguageName;

    public void OnGet()
    {
    }

    public async Task<IActionResult> OnPostAsync()
    {
        if (AuthClaims.GetAccountId(User) is not { } accountId)
        {
            return Redirect($"/{Language}/signin/");
        }

        await sessions.SignOutEverywhereAsync(HttpContext, accountId);
        return Redirect(TargetPaths.Home(Language));
    }
}
