using System.Text;

namespace MotoRefugio.Web.Data;

public static class SnakeCase
{
    public static string From(string name)
    {
        ArgumentException.ThrowIfNullOrEmpty(name);

        var sb = new StringBuilder(name.Length + 8);
        for (var i = 0; i < name.Length; i++)
        {
            var c = name[i];
            if (char.IsUpper(c))
            {
                if (i > 0 && name[i - 1] != '_' && NeedsSeparator(name, i))
                {
                    sb.Append('_');
                }

                sb.Append(char.ToLowerInvariant(c));
            }
            else
            {
                sb.Append(c);
            }
        }

        return sb.ToString();
    }

    private static bool NeedsSeparator(string name, int i)
    {
        var previousIsLowerOrDigit = char.IsLower(name[i - 1]) || char.IsDigit(name[i - 1]);
        var endsAcronym = char.IsUpper(name[i - 1]) && i + 1 < name.Length && char.IsLower(name[i + 1]);
        return previousIsLowerOrDigit || endsAcronym;
    }
}
