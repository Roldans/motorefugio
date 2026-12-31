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
public sealed class BecomeTravellerModel(AppDbContext db, TravellerService travellers, TravellerSwitchService travellerSwitch) : PageModel
{
    [BindProperty]
    public string? Bike { get; set; }

    public bool SwitchOpen { get; private set; }

    public bool AlreadyTraveller { get; private set; }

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

        AlreadyTraveller = account.IsTraveller;
        SwitchOpen = (await travellerSwitch.GetAsync(ct)).Open;
        return Page();
    }

    public async Task<IActionResult> OnPostAsync(CancellationToken ct)
    {
        Response.Headers.CacheControl = "no-store";
        if (AuthClaims.GetAccountId(User) is not { } id)
        {
            return Forbid();
        }

        var result = await travellers.BecomeTravellerAsync(id, Bike, ct);
        switch (result.Outcome)
        {
            case TravellerOutcome.Saved:
            case TravellerOutcome.AlreadyTraveller:
                return Redirect($"/{Language}/account/");
            case TravellerOutcome.NotFound:
                return Forbid();
            case TravellerOutcome.Invalid:
                Errors.UnionWith(result.Errors);
                break;
            default:
                Response.StatusCode = StatusCodes.Status403Forbidden;
                break;
        }

        SwitchOpen = result.Outcome != TravellerOutcome.SwitchClosed;
        ModelState.Clear();
        return Page();
    }
}
