namespace MotoRefugio.Web.Domain;

/// <summary>The fields a traveller fills in when asking to stay (FR-022).</summary>
public sealed record RequestInput(DateOnly ArrivalOn, DateOnly DepartureOn, int People);

/// <summary>The listing's own limits, read from the database by the caller.</summary>
public sealed record RequestLimits(int ListingMaxNights, int ListingMaxPeople);

public static class RequestFields
{
    public const string Arrival = "Arrival";
    public const string Departure = "Departure";
    public const string Nights = "Nights";
    public const string People = "People";
}

public sealed record RequestValidation(IReadOnlyList<string> Invalid, int Nights)
{
    public bool IsValid => Invalid.Count == 0;
}

/// <summary>Pure field rules of a contact request: dates, the five-month horizon, nights and people (FR-022, FR-031, FR-033).</summary>
public static class RequestRules
{
    public const int MaxMonthsAhead = 5;
    public const int MaxNightsLimit = 7;
    public const int MaxPeopleLimit = 5;

    public static RequestValidation Validate(RequestInput input, RequestLimits limits, DateOnly today)
    {
        ArgumentNullException.ThrowIfNull(input);
        ArgumentNullException.ThrowIfNull(limits);
        var invalid = new List<string>();
        if (input.ArrivalOn < today || input.ArrivalOn > today.AddMonths(MaxMonthsAhead))
        {
            invalid.Add(RequestFields.Arrival);
        }

        var nights = input.DepartureOn.DayNumber - input.ArrivalOn.DayNumber;
        if (nights < 1)
        {
            invalid.Add(RequestFields.Departure);
            nights = 0;
        }
        else if (nights > Math.Min(limits.ListingMaxNights, MaxNightsLimit))
        {
            invalid.Add(RequestFields.Nights);
        }

        if (input.People < 1 || input.People > Math.Min(limits.ListingMaxPeople, MaxPeopleLimit))
        {
            invalid.Add(RequestFields.People);
        }

        return new RequestValidation(invalid, nights);
    }
}
