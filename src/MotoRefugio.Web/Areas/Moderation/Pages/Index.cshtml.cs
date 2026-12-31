using Microsoft.AspNetCore.Mvc.RazorPages;

namespace MotoRefugio.Web.Areas.Moderation.Pages;

public sealed class IndexModel : PageModel
{
    public void OnGet() => Response.Headers.CacheControl = "no-store";
}
