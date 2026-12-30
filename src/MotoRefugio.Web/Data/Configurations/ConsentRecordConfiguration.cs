using Microsoft.EntityFrameworkCore;
using Microsoft.EntityFrameworkCore.Metadata.Builders;
using MotoRefugio.Web.Data.Entities;

namespace MotoRefugio.Web.Data.Configurations;

public class ConsentRecordConfiguration : IEntityTypeConfiguration<ConsentRecord>
{
    public void Configure(EntityTypeBuilder<ConsentRecord> builder)
    {
        builder.HasKey(c => c.Id);
        builder.Property(c => c.Kind).IsRequired();
        builder.HasOne<Account>().WithMany().HasForeignKey(c => c.AccountId).OnDelete(DeleteBehavior.Cascade);
        builder.HasOne<LegalTextVersion>().WithMany().HasForeignKey(c => c.LegalTextVersionId).OnDelete(DeleteBehavior.Restrict);
        builder.HasIndex(c => c.AccountId);
        builder.ToTable(t => t.HasCheckConstraint(
            "ck_consent_record_kind",
            "kind IN ('privacy_notice', 'terms', 'listing_publication', 'age_18_plus')"));
    }
}
