using System.Globalization;
using Microsoft.AspNetCore.Mvc;
using Microsoft.AspNetCore.Mvc.RazorPages;
using MotoRefugio.Web.Accounts;

namespace MotoRefugio.Web.Areas.Moderation.Pages;

public sealed class SwitchModel(TravellerSwitchService travellerSwitch) : PageModel
{
    public TravellerSwitchState State { get; private set; } = new(false, 0, TravellerSwitchService.HostTarget);

    public string Language => CultureInfo.CurrentUICulture.TwoLetterISOLanguageName;

    public async Task OnGetAsync(CancellationToken ct)
    {
        Response.Headers.CacheControl = "no-store";
        State = await travellerSwitch.GetAsync(ct);
    }

    public async Task<IActionResult> OnPostAsync(bool open, CancellationToken ct)
    {
        Response.Headers.CacheControl = "no-store";
        await travellerSwitch.SetAsync(open, ct);
        return Redirect($"/{Language}/mod/switch/");
    }
}
