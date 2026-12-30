using Microsoft.EntityFrameworkCore;
using Microsoft.EntityFrameworkCore.Metadata.Builders;
using MotoRefugio.Web.Data.Entities;

namespace MotoRefugio.Web.Data.Configurations;

public class AccountConfiguration : IEntityTypeConfiguration<Account>
{
    public void Configure(EntityTypeBuilder<Account> builder)
    {
        builder.HasKey(a => a.Id);
        builder.HasIndex(a => a.PublicId).IsUnique();
        builder.Property(a => a.Email).HasMaxLength(254).IsRequired();
        builder.Property(a => a.Pseudonym).HasMaxLength(30).IsRequired();
        builder.Property(a => a.Languages).IsRequired();
        builder.Property(a => a.InterfaceLanguage).IsRequired();
        builder.Property(a => a.Bike).HasMaxLength(80);

        // The unique indexes on lower(email) and lower(pseudonym) are created in the AddAccount migration
        // with raw SQL: EF Core cannot model expression indexes, so they are not in the model snapshot.
        builder.ToTable(t =>
        {
            t.HasCheckConstraint("ck_account_interface_language", "interface_language IN ('es', 'it', 'en')");
            t.HasCheckConstraint("ck_account_languages_not_empty", "cardinality(languages) >= 1");
            t.HasCheckConstraint("ck_account_pseudonym_length", "char_length(pseudonym) >= 3");
        });
    }
}
