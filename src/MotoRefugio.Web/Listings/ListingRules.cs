namespace MotoRefugio.Web.Listings;

/// <summary>The fields a host fills in (FR-013, and nothing else).</summary>
public sealed record ListingInput(
    long CityId,
    bool OffersSofa,
    bool OffersRoom,
    bool OffersTent,
    int MaxPeople,
    int MaxNights,
    string? HouseRules,
    bool BikeSpace);

public static class ListingFields
{
    public const string City = "City";
    public const string Offers = "Offers";
    public const string MaxPeople = "MaxPeople";
    public const string MaxNights = "MaxNights";
    public const string HouseRules = "HouseRules";
    public const string Consent = "Consent";
}

public sealed record ListingValidation(IReadOnlyList<string> Invalid, string HouseRules)
{
    public bool IsValid => Invalid.Count == 0;
}

/// <summary>Pure field rules of a listing; the region check needs the database and lives in the service.</summary>
public static class ListingRules
{
    public const int MaxHouseRulesLength = 1000;
    public const int MinPeople = 1;
    public const int MaxPeopleLimit = 5;
    public const int MinNights = 1;
    public const int MaxNightsLimit = 7;

    public static ListingValidation Validate(ListingInput input)
    {
        ArgumentNullException.ThrowIfNull(input);
        var invalid = new List<string>();
        if (input.CityId <= 0)
        {
            invalid.Add(ListingFields.City);
        }

        if (!input.OffersSofa && !input.OffersRoom && !input.OffersTent)
        {
            invalid.Add(ListingFields.Offers);
        }

        if (input.MaxPeople is < MinPeople or > MaxPeopleLimit)
        {
            invalid.Add(ListingFields.MaxPeople);
        }

        if (input.MaxNights is < MinNights or > MaxNightsLimit)
        {
            invalid.Add(ListingFields.MaxNights);
        }

        var rules = input.HouseRules?.Trim() ?? string.Empty;
        if (rules.Length == 0 || rules.Length > MaxHouseRulesLength)
        {
            invalid.Add(ListingFields.HouseRules);
        }

        return new ListingValidation(invalid, rules);
    }
}
