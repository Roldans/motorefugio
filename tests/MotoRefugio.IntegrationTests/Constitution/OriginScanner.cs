using System.Net;
using System.Text.RegularExpressions;

namespace MotoRefugio.IntegrationTests.Constitution;

// Finds URLs that point to another origin (constitution C5). Regex based on purpose: no HTML parser package is approved.
internal static partial class OriginScanner
{
    // Hosts that outgoing links in legal texts may point to (FR-051). Empty today; applies only to <a href> on legal pages.
    public static readonly IReadOnlySet<string> LegalOutboundAllowlist = new HashSet<string>(StringComparer.OrdinalIgnoreCase);

    private static readonly string[] UrlAttributes =
        ["src", "href", "action", "formaction", "srcset", "poster", "data", "cite", "background", "ping", "manifest", "xlink:href", "imagesrcset"];

    [GeneratedRegex(@"<([a-zA-Z][a-zA-Z0-9-]*)\b((?:[^>""']|""[^""]*""|'[^']*')*)>")]
    private static partial Regex TagPattern();

    [GeneratedRegex(@"([a-zA-Z_:][-a-zA-Z0-9_:.]*)\s*=\s*(?:""([^""]*)""|'([^']*)'|([^\s""'>]+))")]
    private static partial Regex AttributePattern();

    [GeneratedRegex(@"<style\b[^>]*>(.*?)</style\s*>", RegexOptions.IgnoreCase | RegexOptions.Singleline)]
    private static partial Regex StyleBlockPattern();

    [GeneratedRegex(@"url\(\s*(?:""([^""]*)""|'([^']*)'|([^)\s""']*))\s*\)", RegexOptions.IgnoreCase)]
    private static partial Regex CssUrlPattern();

    [GeneratedRegex(@"@import\s+(?:url\(\s*)?(?:""([^""]*)""|'([^']*)'|([^)\s;""']+))", RegexOptions.IgnoreCase)]
    private static partial Regex CssImportPattern();

    [GeneratedRegex(@"(?:\b(?:https?|wss?)://|(?:^|[\s,;<(""'])//[A-Za-z0-9\[])", RegexOptions.IgnoreCase)]
    private static partial Regex HeaderUrlPattern();

    [GeneratedRegex(@"^\s*(?:(?:https?|wss?|ftp):|//|/\\|\\/|\\\\)", RegexOptions.IgnoreCase)]
    private static partial Regex ForeignTargetPattern();

    [GeneratedRegex(@"(?:^|;)\s*url\s*=\s*['""]?([^'"";]*)", RegexOptions.IgnoreCase)]
    private static partial Regex MetaRefreshUrlPattern();

    public static bool IsForeign(string target) => ForeignTargetPattern().IsMatch(target);

    public static IReadOnlyList<string> ScanHtml(string html, bool legalPage)
    {
        var found = new List<string>();
        foreach (Match tag in TagPattern().Matches(html))
        {
            var name = tag.Groups[1].Value;
            var values = new Dictionary<string, string>(StringComparer.Ordinal);
            foreach (Match attribute in AttributePattern().Matches(tag.Groups[2].Value))
            {
                var attributeName = attribute.Groups[1].Value.ToLowerInvariant();
                var value = WebUtility.HtmlDecode(FirstValue(attribute, 2));
                values[attributeName] = value;
                if (attributeName == "style")
                {
                    found.AddRange(ScanCss(value));
                }
                else if (Array.IndexOf(UrlAttributes, attributeName) >= 0)
                {
                    AddForeignTargets(found, name, attributeName, value, legalPage);
                }
            }

            AddMetaRefreshTarget(found, name, values);
        }

        foreach (Match block in StyleBlockPattern().Matches(html))
        {
            found.AddRange(ScanCss(block.Groups[1].Value));
        }

        return found;
    }

    public static IReadOnlyList<string> ScanCss(string css)
    {
        var found = new List<string>();
        foreach (var pattern in new[] { CssUrlPattern(), CssImportPattern() })
        {
            foreach (Match match in pattern.Matches(css))
            {
                var value = FirstValue(match, 1);
                if (IsForeign(value))
                {
                    found.Add($"css {value}");
                }
            }
        }

        return found;
    }

    public static IReadOnlyList<string> ScanHeaders(IEnumerable<KeyValuePair<string, IEnumerable<string>>> headers)
    {
        var found = new List<string>();
        foreach (var (name, values) in headers)
        {
            foreach (var value in values)
            {
                if (HeaderUrlPattern().IsMatch(value))
                {
                    found.Add($"header {name}: {value}");
                }
            }
        }

        return found;
    }

    public static IReadOnlyList<string> LocalStylesheets(string html)
    {
        var sheets = new List<string>();
        foreach (Match tag in TagPattern().Matches(html))
        {
            if (!tag.Groups[1].Value.Equals("link", StringComparison.OrdinalIgnoreCase))
            {
                continue;
            }

            var attributes = AttributePattern().Matches(tag.Groups[2].Value)
                .ToDictionary(m => m.Groups[1].Value.ToLowerInvariant(), m => WebUtility.HtmlDecode(FirstValue(m, 2)), StringComparer.Ordinal);
            if (attributes.TryGetValue("rel", out var rel) && rel.Contains("stylesheet", StringComparison.OrdinalIgnoreCase)
                && attributes.TryGetValue("href", out var href) && href.StartsWith('/') && !IsForeign(href))
            {
                sheets.Add(href);
            }
        }

        return sheets;
    }

    private static void AddForeignTargets(List<string> found, string tag, string attribute, string value, bool legalPage)
    {
        var targets = attribute is "srcset" or "imagesrcset"
            ? value.Split(',', StringSplitOptions.RemoveEmptyEntries).Select(c => c.Trim().Split(' ')[0])
            : [value];
        foreach (var target in targets)
        {
            if (!IsForeign(target) || IsAllowedLegalLink(tag, attribute, target, legalPage))
            {
                continue;
            }

            found.Add($"<{tag} {attribute}> {target}");
        }
    }

    private static void AddMetaRefreshTarget(List<string> found, string tag, Dictionary<string, string> values)
    {
        if (!tag.Equals("meta", StringComparison.OrdinalIgnoreCase)
            || !values.TryGetValue("http-equiv", out var equiv) || !equiv.Trim().Equals("refresh", StringComparison.OrdinalIgnoreCase)
            || !values.TryGetValue("content", out var content))
        {
            return;
        }

        var match = MetaRefreshUrlPattern().Match(content);
        if (match.Success && IsForeign(match.Groups[1].Value))
        {
            found.Add($"<meta refresh> {match.Groups[1].Value}");
        }
    }

    private static bool IsAllowedLegalLink(string tag, string attribute, string target, bool legalPage)
        => legalPage
            && tag.Equals("a", StringComparison.OrdinalIgnoreCase)
            && attribute == "href"
            && Uri.TryCreate(target.Trim(), UriKind.Absolute, out var uri)
            && (uri.Scheme == Uri.UriSchemeHttps || uri.Scheme == Uri.UriSchemeHttp)
            && LegalOutboundAllowlist.Contains(uri.Host);

    private static string FirstValue(Match match, int firstValueGroup)
    {
        for (var i = firstValueGroup; i < match.Groups.Count; i++)
        {
            if (match.Groups[i].Success)
            {
                return match.Groups[i].Value;
            }
        }

        return string.Empty;
    }
}
