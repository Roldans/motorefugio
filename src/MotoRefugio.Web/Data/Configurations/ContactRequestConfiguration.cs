using Microsoft.EntityFrameworkCore;
using Microsoft.EntityFrameworkCore.Metadata.Builders;
using MotoRefugio.Web.Data.Entities;

namespace MotoRefugio.Web.Data.Configurations;

public class ContactRequestConfiguration : IEntityTypeConfiguration<ContactRequest>
{
    public const int MaxMessageLength = 500;

    public void Configure(EntityTypeBuilder<ContactRequest> builder)
    {
        builder.HasKey(r => r.Id);
        builder.Property(r => r.Message).IsRequired().HasMaxLength(MaxMessageLength);
        builder.Property(r => r.State).IsRequired();
        builder.HasOne<Account>().WithMany().HasForeignKey(r => r.TravellerId).OnDelete(DeleteBehavior.Cascade);
        builder.HasOne<Account>().WithMany().HasForeignKey(r => r.HostId).OnDelete(DeleteBehavior.Cascade);
        builder.HasOne<Listing>().WithMany().HasForeignKey(r => r.ListingId).OnDelete(DeleteBehavior.SetNull);
        builder.HasIndex(r => r.TravellerId);
        builder.HasIndex(r => r.HostId);
        builder.HasIndex(r => r.ListingId);
        builder.ToTable(t =>
        {
            t.HasCheckConstraint("ck_contact_request_people", "people BETWEEN 1 AND 5");
            t.HasCheckConstraint(
                "ck_contact_request_state",
                "state IN ('pending', 'accepted', 'declined', 'expired', 'withdrawn', 'cancelled')");
            t.HasCheckConstraint("ck_contact_request_dates", "departure_on > arrival_on");
        });
    }
}
