using System.Globalization;
using Microsoft.AspNetCore.Mvc;
using Microsoft.AspNetCore.Mvc.RazorPages;
using MotoRefugio.Web.Accounts;
using MotoRefugio.Web.Auth;
using MotoRefugio.Web.Data.Entities;
using MotoRefugio.Web.Web;

namespace MotoRefugio.Web.Pages.Signup;

public sealed class IndexModel(
    PendingSignup pending, SignupService signup, SessionService sessions, TravellerSwitchService travellerSwitch) : PageModel
{
    public const string RoleHost = "host";

    public const string RoleTraveller = "traveller";

    public const string TravellerClosedError = "TravellerClosed";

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

    [BindProperty]
    public string? Role { get; set; }

    [BindProperty]
    public string? Bike { get; set; }

    public bool TravellerOpen { get; private set; }

    public HashSet<string> Errors { get; } = new(StringComparer.Ordinal);

    public string Language => CultureInfo.CurrentUICulture.TwoLetterISOLanguageName;

    public async Task<IActionResult> OnGetAsync(CancellationToken ct)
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
        Role = RoleHost;
        TravellerOpen = (await travellerSwitch.GetAsync(ct)).Open;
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

        var traveller = string.Equals(Role, RoleTraveller, StringComparison.Ordinal);
        var result = await signup.CompleteAsync(
            new SignupRequest(email, Pseudonym, Languages, InterfaceLanguage, Over18, AcceptPrivacy, AcceptTerms, traveller, Bike), ct);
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
            case AccountOutcome.TravellerClosed:
                Errors.Add(TravellerClosedError);
                break;
            default:
                Errors.UnionWith(result.Errors);
                break;
        }

        Role = traveller && !Errors.Contains(TravellerClosedError) ? RoleTraveller : RoleHost;
        TravellerOpen = (await travellerSwitch.GetAsync(ct)).Open;
        Over18 = false;
        AcceptPrivacy = false;
        AcceptTerms = false;
        ModelState.Clear();
        return Page();
    }
}
