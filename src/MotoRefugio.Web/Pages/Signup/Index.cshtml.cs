using System.Globalization;
using Microsoft.AspNetCore.Mvc;
using Microsoft.AspNetCore.Mvc.RazorPages;
using MotoRefugio.Web.Accounts;
using MotoRefugio.Web.Auth;
using MotoRefugio.Web.Data.Entities;
using MotoRefugio.Web.Web;

namespace MotoRefugio.Web.Pages.Signup;

public sealed class IndexModel(PendingSignup pending, SignupService signup, SessionService sessions) : PageModel
{
    [BindProperty(SupportsGet = true, Name = "p")]
    public string? P { get; set; }

    [BindProperty]
    public string? Pseudonym { get; set; }

    [BindProperty]
    public List<string> Languages { get; set; } = [];

    [BindProperty]
    public string? InterfaceLanguage { get; set; }

    [BindProperty]
    public bool Over18 { get; set; }

    [BindProperty]
    public bool AcceptPrivacy { get; set; }

    [BindProperty]
    public bool AcceptTerms { get; set; }

    public HashSet<string> Errors { get; } = new(StringComparer.Ordinal);

    public string Language => CultureInfo.CurrentUICulture.TwoLetterISOLanguageName;

    public IActionResult OnGet()
    {
        Response.Headers.CacheControl = "no-store";
        if (User.Identity?.IsAuthenticated == true)
        {
            return Redirect($"/{Language}/account/");
        }

        if (pending.Unprotect(P) is null)
        {
            return Redirect($"/{Language}/signin/");
        }

        InterfaceLanguage = Language;
        Languages = [Language];
        return Page();
    }

    public async Task<IActionResult> OnPostAsync(CancellationToken ct)
    {
        Response.Headers.CacheControl = "no-store";
        if (User.Identity?.IsAuthenticated == true)
        {
            return Redirect($"/{Language}/account/");
        }

        if (pending.Unprotect(P) is not { } email)
        {
            return Redirect($"/{Language}/signin/");
        }

        var result = await signup.CompleteAsync(
            new SignupRequest(email, Pseudonym, Languages, InterfaceLanguage, Over18, AcceptPrivacy, AcceptTerms), ct);
        switch (result.Outcome)
        {
            case AccountOutcome.Saved when result.Account is { } account:
                await sessions.SignInAsync(HttpContext, account, SignInKinds.Magic);
                return Redirect($"/{account.InterfaceLanguage}/account/");
            case AccountOutcome.EmailTaken:
                return Redirect($"/{Language}/signin/");
            case AccountOutcome.Unavailable:
                return StatusCode(StatusCodes.Status503ServiceUnavailable);
            case AccountOutcome.PseudonymTaken:
                Errors.Add(AccountFields.Pseudonym);
                break;
            default:
                Errors.UnionWith(result.Errors);
                break;
        }

        Over18 = false;
        AcceptPrivacy = false;
        AcceptTerms = false;
        ModelState.Clear();
        return Page();
    }
}
