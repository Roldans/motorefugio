using System.Globalization;
using Microsoft.AspNetCore.Mvc;
using Microsoft.AspNetCore.Mvc.RazorPages;
using MotoRefugio.Web.Auth;

namespace MotoRefugio.Web.Pages.SignIn;

public sealed class SignOutModel(SessionService sessions) : PageModel
{
    public string Language => CultureInfo.CurrentUICulture.TwoLetterISOLanguageName;

    public void OnGet()
    {
    }

    public async Task<IActionResult> OnPostAsync()
    {
        if (User.Identity?.IsAuthenticated != true)
        {
            return Redirect($"/{Language}/signin/");
        }

        await sessions.SignOutAsync(HttpContext);
        return Redirect(TargetPaths.Home(Language));
    }
}
