using System.Globalization;
using System.Text.RegularExpressions;
using Microsoft.AspNetCore.Mvc;
using Microsoft.AspNetCore.Mvc.Razor;
using Microsoft.AspNetCore.Mvc.RazorPages;
using Microsoft.EntityFrameworkCore;
using MotoRefugio.Web.Data;

namespace MotoRefugio.Web.Pages.Legal;

public partial class DocumentModel(AppDbContext db, IRazorViewEngine viewEngine) : PageModel
{
    private static readonly HashSet<string> Documents =
        new(["privacy_notice", "cookie_notice", "terms", "community_rules"], StringComparer.Ordinal);

    [GeneratedRegex("^[a-z0-9][a-z0-9-]*$")]
    private static partial Regex VersionPattern();

    public string PartialPath { get; private set; } = string.Empty;

    public async Task<IActionResult> OnGetAsync(string document, string? version, CancellationToken ct)
    {
        if (!Documents.Contains(document) || (version is not null && !VersionPattern().IsMatch(version)))
        {
            return NotFound();
        }

        var resolved = await ResolveVersionAsync(document, version, ct);
        if (resolved is null)
        {
            return NotFound();
        }

        var language = CultureInfo.CurrentUICulture.TwoLetterISOLanguageName;
        var path = $"/Pages/Legal/Texts/{document}/{resolved}/{language}.cshtml";
        if (!viewEngine.GetView(executingFilePath: null, viewPath: path, isMainPage: false).Success)
        {
            return NotFound();
        }

        PartialPath = path;
        return Page();
    }

    private async Task<string?> ResolveVersionAsync(string document, string? version, CancellationToken ct)
    {
        var rows = db.Set<Data.Entities.LegalTextVersion>().AsNoTracking().Where(v => v.Document == document);
        if (version is not null)
        {
            return await rows.Where(v => v.Version == version).Select(v => v.Version).FirstOrDefaultAsync(ct);
        }

        return await rows.OrderByDescending(v => v.PublishedOn).ThenByDescending(v => v.Id)
            .Select(v => v.Version).FirstOrDefaultAsync(ct);
    }
}
