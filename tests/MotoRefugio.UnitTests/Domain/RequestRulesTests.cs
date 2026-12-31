using MotoRefugio.Web.Domain;
using Xunit;

namespace MotoRefugio.UnitTests.Domain;

public class RequestRulesTests
{
    private static readonly DateOnly Today = new(2027, 1, 31);

    private static RequestValidation Check(
        DateOnly? arrival = null, int nights = 2, int people = 1, int listingNights = 7, int listingPeople = 5, DateOnly? today = null)
    {
        var from = arrival ?? Today;
        return RequestRules.Validate(
            new RequestInput(from, from.AddDays(nights), people),
            new RequestLimits(listingNights, listingPeople),
            today ?? Today);
    }

    private static RequestValidation CheckDates(DateOnly arrival, DateOnly departure)
        => RequestRules.Validate(new RequestInput(arrival, departure, 1), new RequestLimits(7, 5), Today);

    [Fact]
    public void Arrival_Today_IsValid() => Assert.True(Check(Today).IsValid);

    [Fact]
    public void Arrival_Yesterday_IsInvalid() => Assert.Contains(RequestFields.Arrival, Check(Today.AddDays(-1)).Invalid);

    [Fact]
    public void Arrival_AtFiveMonthsAhead_IsValid() => Assert.True(Check(new DateOnly(2027, 6, 30)).IsValid);

    [Fact]
    public void Arrival_OneDayPastFiveMonths_IsInvalid()
        => Assert.Contains(RequestFields.Arrival, Check(new DateOnly(2027, 7, 1)).Invalid);

    [Fact]
    public void FiveMonthLimit_ClampsAtMonthEnd()
    {
        var today = new DateOnly(2027, 9, 30);
        Assert.True(Check(new DateOnly(2028, 2, 29), today: today).IsValid);
        Assert.Contains(RequestFields.Arrival, Check(new DateOnly(2028, 3, 1), today: today).Invalid);
    }

    [Fact]
    public void Departure_SameDayAsArrival_IsInvalid()
    {
        var result = CheckDates(Today, Today);
        Assert.Contains(RequestFields.Departure, result.Invalid);
        Assert.Equal(0, result.Nights);
    }

    [Fact]
    public void Departure_BeforeArrival_IsInvalid()
        => Assert.Contains(RequestFields.Departure, CheckDates(Today.AddDays(3), Today.AddDays(1)).Invalid);

    [Fact]
    public void Nights_One_IsValid() => Assert.True(Check(nights: 1).IsValid);

    [Fact]
    public void Nights_EqualToListingMax_IsValid() => Assert.True(Check(nights: 3, listingNights: 3).IsValid);

    [Fact]
    public void Nights_OneOverListingMax_IsInvalid()
        => Assert.Contains(RequestFields.Nights, Check(nights: 4, listingNights: 3).Invalid);

    [Fact]
    public void Nights_ListingMax7_Eight_IsInvalid()
        => Assert.Contains(RequestFields.Nights, Check(nights: 8, listingNights: 7).Invalid);

    [Fact]
    public void Nights_Seven_WithListingMax7_IsValid() => Assert.True(Check(nights: 7, listingNights: 7).IsValid);

    [Fact]
    public void People_Zero_IsInvalid() => Assert.Contains(RequestFields.People, Check(people: 0).Invalid);

    [Fact]
    public void People_One_IsValid() => Assert.True(Check(people: 1).IsValid);

    [Fact]
    public void People_EqualToListingMax_IsValid() => Assert.True(Check(people: 3, listingPeople: 3).IsValid);

    [Fact]
    public void People_OneOverListingMax_IsInvalid()
        => Assert.Contains(RequestFields.People, Check(people: 4, listingPeople: 3).Invalid);

    [Fact]
    public void People_Six_IsInvalid_EvenIfListingMaxWereLarger()
        => Assert.Contains(RequestFields.People, Check(people: 6, listingPeople: 9).Invalid);

    [Fact]
    public void People_Five_IsValid_WhenListingMaxIsLarger() => Assert.True(Check(people: 5, listingPeople: 9).IsValid);

    [Fact]
    public void Nights_Seven_IsValid_WhenListingMaxIs9() => Assert.True(Check(nights: 7, listingNights: 9).IsValid);

    [Fact]
    public void Nights_Eight_IsInvalid_WhenListingMaxIs9() => Assert.Contains(RequestFields.Nights, Check(nights: 8, listingNights: 9).Invalid);

    [Fact]
    public void MultipleProblems_AreAllReported()
    {
        var result = RequestRules.Validate(
            new RequestInput(Today.AddDays(-1), Today.AddDays(10), 0), new RequestLimits(3, 2), Today);
        Assert.Equal([RequestFields.Arrival, RequestFields.Nights, RequestFields.People], result.Invalid);
        Assert.False(result.IsValid);
    }

    [Fact]
    public void ValidRequest_HasNoInvalidFields_AndReportsNights()
    {
        var result = Check(nights: 4, people: 2);
        Assert.Empty(result.Invalid);
        Assert.True(result.IsValid);
        Assert.Equal(4, result.Nights);
    }

    [Theory]
    [InlineData(1, 1)]
    [InlineData(7, 7)]
    [InlineData(14, 7)]
    public void EffectiveMaxNights_IsTheHostsLimit_CappedAtSeven(int listing, int expected)
        => Assert.Equal(expected, RequestRules.EffectiveMaxNights(listing));

    [Theory]
    [InlineData(1, 1)]
    [InlineData(5, 5)]
    [InlineData(9, 5)]
    public void EffectiveMaxPeople_IsTheHostsLimit_CappedAtFive(int listing, int expected)
        => Assert.Equal(expected, RequestRules.EffectiveMaxPeople(listing));
}
