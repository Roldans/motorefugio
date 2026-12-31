using System.Collections.Frozen;
using System.Globalization;
using System.Text;

namespace MotoRefugio.Web.Accounts;

public enum PseudonymCheck
{
    Ok,
    Empty,
    TooShort,
    TooLong,
    LooksLikeEmail,
    LooksLikePhone,
    Invalid,
}

public readonly record struct PseudonymResult(PseudonymCheck Check, string? Value)
{
    public bool IsOk => Check == PseudonymCheck.Ok;
}

public enum BikeCheck
{
    Ok,
    Empty,
    TooLong,
    Invalid,
}

public readonly record struct BikeResult(BikeCheck Check, string? Value)
{
    public bool IsOk => Check == BikeCheck.Ok;
}

public static class AccountRules
{
    public const int MaxBikeLength = 80;

    public const int MinPseudonymLength = 3;

    public const int MaxPseudonymLength = 30;

    public const int PhoneDigitLimit = 7;

    /// <summary>ISO 639-1 codes a person can say they speak, with the native name shown next to the code.</summary>
    public static readonly IReadOnlyList<KeyValuePair<string, string>> SpokenLanguageList =
    [
        new("es", "Español"),
        new("it", "Italiano"),
        new("en", "English"),
        new("fr", "Français"),
        new("de", "Deutsch"),
        new("pt", "Português"),
        new("ca", "Català"),
        new("gl", "Galego"),
        new("eu", "Euskara"),
        new("nl", "Nederlands"),
        new("pl", "Polski"),
    ];

    public static readonly IReadOnlyDictionary<string, string> SpokenLanguages =
        SpokenLanguageList.ToFrozenDictionary(StringComparer.Ordinal);

    public static PseudonymResult ValidatePseudonym(string? raw)
    {
        var value = raw?.Trim();
        if (string.IsNullOrEmpty(value))
        {
            return new PseudonymResult(PseudonymCheck.Empty, null);
        }

        if (value.Any(c => char.IsControl(c) || char.GetUnicodeCategory(c) == UnicodeCategory.Format))
        {
            return new PseudonymResult(PseudonymCheck.Invalid, null);
        }

        if (value.Length < MinPseudonymLength)
        {
            return new PseudonymResult(PseudonymCheck.TooShort, null);
        }

        if (value.Length > MaxPseudonymLength)
        {
            return new PseudonymResult(PseudonymCheck.TooLong, null);
        }

        var folded = value.Normalize(NormalizationForm.FormKC);
        if (value.Contains('@', StringComparison.Ordinal) || folded.Contains('@', StringComparison.Ordinal)
            || value.Contains('\uFF20', StringComparison.Ordinal) || value.Contains('\uFE6B', StringComparison.Ordinal))
        {
            return new PseudonymResult(PseudonymCheck.LooksLikeEmail, null);
        }

        if (value.Count(char.IsDigit) >= PhoneDigitLimit)
        {
            return new PseudonymResult(PseudonymCheck.LooksLikePhone, null);
        }

        return new PseudonymResult(PseudonymCheck.Ok, value);
    }

    public static BikeResult ValidateBike(string? raw)
    {
        var value = raw?.Trim();
        if (string.IsNullOrEmpty(value))
        {
            return new BikeResult(BikeCheck.Empty, null);
        }

        if (value.Any(c => char.IsControl(c) || char.GetUnicodeCategory(c) == UnicodeCategory.Format))
        {
            return new BikeResult(BikeCheck.Invalid, null);
        }

        return value.Length > MaxBikeLength
            ? new BikeResult(BikeCheck.TooLong, null)
            : new BikeResult(BikeCheck.Ok, value);
    }

    /// <summary>Distinct, known codes in the order given; null when the set is empty or holds an unknown code.</summary>
    public static string[]? NormaliseLanguages(IEnumerable<string?>? codes)
    {
        var result = new List<string>();
        foreach (var code in codes ?? [])
        {
            if (code is null || !SpokenLanguages.ContainsKey(code))
            {
                return null;
            }

            if (!result.Contains(code, StringComparer.Ordinal))
            {
                result.Add(code);
            }
        }

        return result.Count == 0 ? null : [.. result];
    }
}
