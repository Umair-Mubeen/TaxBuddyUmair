from django.db import models
from django.contrib.auth.models import User
from django.shortcuts import render
from django.utils.text import slugify
from django.utils import timezone


# ─────────────────────────────────────────────────────────────
# BLOG
# ─────────────────────────────────────────────────────────────

class Blog(models.Model):
    STATUS_CHOICES = [('draft', 'Draft'), ('published', 'Published')]
    TYPE_CHOICES = [('income_tax', 'Income Tax'), ('sales_tax', 'Sales Tax'),
                    ('general', 'General'), ('freelancer', 'Freelancer')]

    title = models.CharField(max_length=300)
    slug = models.SlugField(max_length=350, unique=True, blank=True)
    category = models.CharField(max_length=100, blank=True)
    type = models.CharField(max_length=50, choices=TYPE_CHOICES, default='general')
    content = models.TextField()
    featured_image = models.ImageField(upload_to='blog_images/', null=True, blank=True)
    author = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='draft')
    tag = models.CharField(max_length=500, blank=True, help_text="Comma-separated tags")
    meta_title = models.CharField(max_length=200, blank=True)
    meta_description = models.TextField(max_length=300, blank=True)
    view_count = models.PositiveIntegerField(default=0)
    is_deleted = models.BooleanField(default=False)
    deleted_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'Blog'
        verbose_name_plural = 'Blogs'

    def __str__(self):
        return self.title

    def save(self, *args, **kwargs):
        if not self.slug:
            base = slugify(self.title)
            slug = base
            n = 1
            while Blog.objects.filter(slug=slug).exists():
                slug = f"{base}-{n}"
                n += 1
            self.slug = slug
        super().save(*args, **kwargs)

    def get_tags_list(self):
        if self.tag:
            return [t.strip() for t in self.tag.split(',') if t.strip()]
        return []


class Comment(models.Model):
    STATUS_CHOICES = [(0, 'Pending'), (1, 'Approved'), (2, 'Rejected')]

    blog = models.ForeignKey(Blog, on_delete=models.CASCADE, related_name='comments', null=True, blank=True)
    slug = models.SlugField(max_length=350, blank=True)
    name = models.CharField(max_length=100)
    email_address = models.EmailField()
    comment = models.TextField()
    status = models.IntegerField(choices=STATUS_CHOICES, default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.name} on {self.slug}"


# ─────────────────────────────────────────────────────────────
# CONTACT
# ─────────────────────────────────────────────────────────────

class Contact(models.Model):
    first_name = models.CharField(max_length=100)
    last_name = models.CharField(max_length=100, blank=True)
    phone_number = models.CharField(max_length=20, blank=True)
    email_address = models.EmailField()
    subject = models.CharField(max_length=200, blank=True)
    additional_details = models.TextField(blank=True)
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.first_name} {self.last_name} – {self.email_address}"


# ─────────────────────────────────────────────────────────────
# TAX BRACKETS
# ─────────────────────────────────────────────────────────────

class TaxBracket(models.Model):
    """Salary Individual tax brackets."""
    year = models.CharField(max_length=20)  # e.g. "2025-2026"
    income_min = models.DecimalField(max_digits=15, decimal_places=2)
    income_max = models.DecimalField(max_digits=15, decimal_places=2, null=True, blank=True)
    rate = models.DecimalField(max_digits=5, decimal_places=4)  # e.g. 0.05 = 5%
    base_income = models.DecimalField(max_digits=15, decimal_places=2, default=0)
    base_tax = models.DecimalField(max_digits=15, decimal_places=2, default=0)

    class Meta:
        ordering = ['year', 'income_min']
        verbose_name = 'Salary Tax Bracket'

    def __str__(self):
        return f"{self.year} | {self.income_min} – {self.income_max or '∞'} @ {self.rate * 100:.1f}%"


class Business_AOP_Slab(models.Model):
    """Business Individual / AOP tax slabs."""
    year = models.CharField(max_length=20)
    income_min = models.DecimalField(max_digits=15, decimal_places=2)
    income_max = models.DecimalField(max_digits=15, decimal_places=2, null=True, blank=True)
    rate = models.DecimalField(max_digits=5, decimal_places=4)
    base_income = models.DecimalField(max_digits=15, decimal_places=2, default=0)
    base_tax = models.DecimalField(max_digits=15, decimal_places=2, default=0)

    class Meta:
        ordering = ['year', 'income_min']
        verbose_name = 'Business/AOP Slab'

    def __str__(self):
        return f"Biz/AOP {self.year} | {self.income_min} – {self.income_max or '∞'}"


class Property_Business_AOP_Slab(models.Model):
    """Rental / Property income slabs."""
    year = models.CharField(max_length=20)
    income_min = models.DecimalField(max_digits=15, decimal_places=2)
    income_max = models.DecimalField(max_digits=15, decimal_places=2, null=True, blank=True)
    rate = models.DecimalField(max_digits=5, decimal_places=4)
    base_income = models.DecimalField(max_digits=15, decimal_places=2, default=0)
    base_tax = models.DecimalField(max_digits=15, decimal_places=2, default=0)

    class Meta:
        ordering = ['year', 'income_min']
        verbose_name = 'Property/Rental Slab'

    def __str__(self):
        return f"Property {self.year} | {self.income_min}"


class SuperTax4CRate(models.Model):
    tax_year = models.IntegerField()
    income_from = models.DecimalField(max_digits=15, decimal_places=2)
    income_to = models.DecimalField(max_digits=15, decimal_places=2, null=True, blank=True)
    rate = models.DecimalField(max_digits=5, decimal_places=4)

    class Meta:
        ordering = ['tax_year', 'income_from']
        verbose_name = 'Super Tax 4C Rate'

    def __str__(self):
        return f"Super Tax {self.tax_year} | {self.income_from} @ {self.rate * 100:.1f}%"


# ─────────────────────────────────────────────────────────────
# MCQ / QUIZ
# ─────────────────────────────────────────────────────────────

class Category(models.Model):
    name = models.CharField(max_length=100)
    order = models.PositiveIntegerField(default=0)
    slug = models.SlugField(max_length=120, unique=True, blank=True)

    class Meta:
        ordering = ['order', 'name']
        verbose_name_plural = 'Categories'

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.name)
        super().save(*args, **kwargs)


class Tag(models.Model):
    name = models.CharField(max_length=80, unique=True)
    slug = models.SlugField(unique=True, blank=True)

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.name)
        super().save(*args, **kwargs)


class Question(models.Model):
    DIFFICULTY_CHOICES = [('basic', 'Basic'), ('medium', 'Medium'), ('advanced', 'Advanced')]

    question_text = models.TextField()
    category = models.CharField(max_length=100, blank=True)
    explanation = models.TextField(blank=True)
    section_ref = models.CharField(max_length=200, blank=True, help_text="e.g. ITO 2001, Section 155")
    difficulty = models.CharField(max_length=20, choices=DIFFICULTY_CHOICES, default='basic')
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['category', 'id']

    def __str__(self):
        return self.question_text[:80]


class Option(models.Model):
    question = models.ForeignKey(Question, on_delete=models.CASCADE, related_name='options')
    option_text = models.CharField(max_length=500)
    is_correct = models.BooleanField(default=False)

    def __str__(self):
        return f"{'✓' if self.is_correct else '✗'} {self.option_text[:60]}"


# ─────────────────────────────────────────────────────────────
# TESTIMONIALS & FAQ  (new — used by homepage)
# ─────────────────────────────────────────────────────────────

class Testimonial(models.Model):
    name = models.CharField(max_length=100)
    role = models.CharField(max_length=150, blank=True)
    initials = models.CharField(max_length=4, blank=True)
    text = models.TextField()
    rating = models.PositiveSmallIntegerField(default=5)
    is_active = models.BooleanField(default=True)
    order = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['order', '-created_at']

    def __str__(self):
        return f"{self.name} – {self.role}"

    def stars(self):
        return '★' * self.rating + '☆' * (5 - self.rating)


class FAQ(models.Model):
    CATEGORY_CHOICES = [
        ('filer',    'Filer Status'),
        ('property', 'Property Tax'),
        ('salary',   'Salary Tax'),
        ('banking',  'Banking & Investments'),
        ('sales',    'Sales Tax'),
        ('general',  'General'),
    ]

    question = models.CharField(max_length=300)
    answer   = models.TextField()
    category = models.CharField(
        max_length=20,
        choices=CATEGORY_CHOICES,
        default='general',
        help_text="Used for filtering on homepage"
    )
    order      = models.PositiveIntegerField(default=0)
    is_active  = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['category', 'order']
        verbose_name = 'FAQ'
        verbose_name_plural = 'FAQs'

    def __str__(self):
        return self.question[:80]


class WithholdingTaxRate(models.Model):
    """
    Stores WHT and Advance Tax rates for Section-wise display.
    Used by the WHT rates page and admin panel.
    """
    CATEGORY_CHOICES = [
        ('property', 'Property Sale / Purchase'),
        ('banking', 'Banking & Finance'),
        ('salary', 'Salary & Employment'),
        ('business', 'Business / Contracts'),
        ('advance', 'Advance Tax'),
        ('other', 'Other Payments'),
    ]

    category = models.CharField(max_length=50, choices=CATEGORY_CHOICES)
    section = models.CharField(max_length=100, help_text="e.g. Section 153(1)(b)")
    description = models.CharField(max_length=300, help_text="e.g. Payments for services")
    filer_rate = models.CharField(max_length=50, help_text="e.g. 4.5% or PKR 10,000")
    late_filer_rate = models.CharField(max_length=50, blank=True, help_text="e.g. 7.5%")
    non_filer_rate = models.CharField(max_length=50, blank=True, help_text="e.g. 11.5%")
    who_deducts = models.CharField(max_length=200, blank=True, help_text="e.g. Prescribed persons")
    threshold = models.CharField(max_length=200, blank=True, help_text="e.g. Above PKR 50,000")
    tax_year = models.CharField(max_length=20, default='2025-2026')
    notes = models.TextField(blank=True)
    order = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['category', 'order', 'section']
        verbose_name = 'Withholding Tax Rate'
        verbose_name_plural = 'Withholding Tax Rates'

    def __str__(self):
        return f"{self.section} — {self.description[:50]}"



class TaxGuide(models.Model):
    CATEGORY = [
        ('income_tax', 'Income Tax'),
        ('sales_tax', 'Sales Tax'),
    ]
    title       = models.CharField(max_length=300)
    slug        = models.SlugField(unique=True)
    summary     = models.TextField()        # 300-500 words
    category    = models.CharField(max_length=20, choices=CATEGORY)
    related_blog = models.ForeignKey(      # Blog post ka link
        'Blog', null=True, blank=True,
        on_delete=models.SET_NULL
    )
    order       = models.PositiveIntegerField(default=0)
    is_active   = models.BooleanField(default=True)



# ══════════════════════════════════════════════════════════════
# 1. models.py — Add this model
# ══════════════════════════════════════════════════════════════

class ATLRecord(models.Model):
    ntn         = models.CharField(max_length=20, db_index=True)
    name        = models.CharField(max_length=300, blank=True)
    business_name = models.CharField(max_length=300, blank=True)
    tax_year    = models.CharField(max_length=10, default='2025')
    created_at  = models.DateTimeField(auto_now_add=True)
    updated_at  = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['ntn']
        verbose_name = 'ATL Record'
        indexes = [
            models.Index(fields=['ntn']),
        ]

    def __str__(self):
        return f"{self.ntn} — {self.name}"

    @property
    def is_cnic(self):
        """NTN with 13 digits = individual CNIC"""
        return len(str(self.ntn).replace('-', '')) == 13

    @property
    def display_name(self):
        return self.business_name or self.name or 'N/A'


# ══════════════════════════════════════════════════════════════
# 2. management/commands/update_atl.py
#    Path: TaxBuddyApp/management/commands/update_atl.py
#    Run: python manage.py update_atl
# ══════════════════════════════════════════════════════════════

import requests
import openpyxl
from io import BytesIO
from django.core.management.base import BaseCommand
from TaxBuddyApp.models import ATLRecord
import logging

logger = logging.getLogger(__name__)

class Command(BaseCommand):
    help = 'Download and update ATL from FBR'

    def handle(self, *args, **kwargs):
        self.stdout.write('Downloading ATL from FBR...')

        ATL_URL = 'https://www.fbr.gov.pk/download-atl/132041'

        try:
            response = requests.get(
                ATL_URL,
                timeout=120,
                headers={'User-Agent': 'Mozilla/5.0'}
            )
            response.raise_for_status()
        except Exception as e:
            self.stdout.write(self.style.ERROR(f'Download failed: {e}'))
            return

        try:
            wb = openpyxl.load_workbook(BytesIO(response.content), read_only=True)
            ws = wb.active
        except Exception as e:
            self.stdout.write(self.style.ERROR(f'Excel parse failed: {e}'))
            return

        self.stdout.write('Clearing old records...')
        ATLRecord.objects.all().delete()

        batch = []
        count = 0

        for row in ws.iter_rows(min_row=2, values_only=True):
            # Columns: S#, NTN, Name, Business Name
            if not row or not row[1]:
                continue

            ntn           = str(row[1]).strip().replace('-', '').replace(' ', '')
            name          = str(row[2] or '').strip()
            business_name = str(row[3] or '').strip()

            if not ntn or ntn in ('None', 'NTN', ''):
                continue

            batch.append(ATLRecord(
                ntn=ntn,
                name=name,
                business_name=business_name,
                tax_year='2025',
            ))
            count += 1

            # Bulk insert every 5000 records
            if len(batch) >= 5000:
                ATLRecord.objects.bulk_create(batch, ignore_conflicts=True)
                batch = []
                self.stdout.write(f'  Imported {count} records...')

        # Insert remaining
        if batch:
            ATLRecord.objects.bulk_create(batch, ignore_conflicts=True)

        self.stdout.write(self.style.SUCCESS(
            f'✓ ATL updated successfully — {count} records imported'
        ))


# ══════════════════════════════════════════════════════════════
# 3. views.py — Add this view
# ══════════════════════════════════════════════════════════════

from django.db.models import Q

def atl_check_view(request):
    """Render ATL check page"""
    return render(request, 'atl-check.html', {
        'atl_total': ATLRecord.objects.count(),
        'atl_updated': ATLRecord.objects.order_by('-updated_at').first(),
    })


def atl_search_api(request):
    """AJAX API — search ATL by CNIC or NTN"""
    from django.http import JsonResponse

    query = request.GET.get('q', '').strip().replace('-', '').replace(' ', '')

    if not query:
        return JsonResponse({'found': False, 'error': 'Please enter CNIC or NTN'})

    if len(query) < 7:
        return JsonResponse({'found': False, 'error': 'Enter at least 7 digits'})

    # Search DB
    record = ATLRecord.objects.filter(ntn__icontains=query).first()

    if record:
        return JsonResponse({
            'found': True,
            'status': 'Active Filer ✅',
            'ntn': record.ntn,
            'name': record.display_name,
            'tax_year': record.tax_year,
            'message': f'{record.display_name} is an Active Filer on FBR ATL {record.tax_year}',
        })
    else:
        return JsonResponse({
            'found': False,
            'status': 'Not Found ❌',
            'message': f'No record found for {query} in ATL. This person may be a Non-Filer or the ATL may not be updated yet.',
        })




class WHTRate(models.Model):
    """
    Withholding Tax Rate Card — Finance Act 2025 / Tax Year 2025-26
    Source: FBR Official WHT Rate Card (Updated up to June 30, 2025)
    """

    NATURE_CHOICES = [
        ('WHT', 'Withholding Tax'),
        ('Advance Tax', 'Advance Tax'),
    ]

    TYPE_CHOICES = [
        ('Final Tax', 'Final Tax'),
        ('Adjustable', 'Adjustable'),
        ('Minimum Tax', 'Minimum Tax'),
        ('Separate Block', 'Separate Block'),
        ('Fixed Amount', 'Fixed Amount'),
    ]

    RATE_KIND_CHOICES = [
        ('percentage', 'Percentage'),   # normal % rate
        ('fixed',      'Fixed Amount'), # Rs. fixed amount (vehicles, etc.)
        ('slab',       'Slab-Based'),   # graduated slabs (salary, rent)
        ('per_unit',   'Per Unit'),     # Rs. per kg / per seat
    ]

    CAT_CHOICES = [
        ('property',   'Property'),
        ('banking',    'Banking & Finance'),
        ('dividends',  'Dividends'),
        ('imports',    'Imports'),
        ('goods',      'Goods / Supplies'),
        ('services',   'Services'),
        ('contracts',  'Contracts'),
        ('exports',    'Exports'),
        ('rent',       'Rent'),
        ('prizes',     'Prizes & Winnings'),
        ('vehicles',   'Vehicles'),
        ('salary',     'Salary'),
        ('other',      'Other'),
    ]

    # ── Identity ────────────────────────────────────────────────
    uid         = models.CharField(max_length=40, unique=True,
                                   help_text="Unique slug e.g. 236C_upto50m")
    section     = models.CharField(max_length=30,
                                   help_text="ITO section e.g. 236C, 153(1)(b)")
    cat         = models.CharField(max_length=20, choices=CAT_CHOICES)
    name        = models.CharField(max_length=250)
    sub         = models.CharField(max_length=400, blank=True)

    # ── Rates ────────────────────────────────────────────────────
    rate_kind   = models.CharField(max_length=12, choices=RATE_KIND_CHOICES,
                                   default='percentage')
    filer       = models.DecimalField(max_digits=12, decimal_places=4,
                                      help_text="ATL / Filer rate (% or Rs.)")
    late_filer  = models.DecimalField(max_digits=12, decimal_places=4,
                                      help_text="Late Filer rate (% or Rs.)")
    non_filer   = models.DecimalField(max_digits=12, decimal_places=4,
                                      help_text="Non-ATL rate (% or Rs.)")

    # ── Classification ───────────────────────────────────────────
    nature      = models.CharField(max_length=20, choices=NATURE_CHOICES)
    tax_type    = models.CharField(max_length=20, choices=TYPE_CHOICES,
                                   db_column='type')

    # ── Meta ─────────────────────────────────────────────────────
    notes       = models.TextField(blank=True)
    tax_year    = models.CharField(max_length=10, default='2025-26',
                                   db_index=True)
    schedule_ref = models.CharField(max_length=200, blank=True,
                                    help_text="FBR Schedule reference")
    is_active   = models.BooleanField(default=True)
    sort_order  = models.PositiveSmallIntegerField(default=0)

    slab_min = models.BigIntegerField(null=True, blank=True,
                                      help_text="Lower bound of slab e.g. 600001")
    slab_max = models.BigIntegerField(null=True, blank=True,
                                      help_text="Upper bound of slab, NULL = no limit")
    base_tax = models.DecimalField(max_digits=12, decimal_places=2,
                                   null=True, blank=True,
                                   help_text="Fixed tax before applying rate e.g. 6000")

    class Meta:
        db_table  = 'wht_rates'
        ordering  = ['sort_order', 'section', 'uid']
        indexes   = [
            models.Index(fields=['tax_year', 'cat']),
            models.Index(fields=['section']),
        ]

    def __str__(self):
        return f"[{self.section}] {self.name} ({self.tax_year})"


# ════════════════════════════════════════════════════════════
# 1. models.py — ADD at the end (same file as Blog model)
# ════════════════════════════════════════════════════════════

class SearchQuery(models.Model):
    """Logs every site search. High-count terms with 0 results
    = your next articles / glossary entries (Product Bible #3, #4)."""
    term = models.CharField(max_length=200, unique=True, db_index=True)
    count = models.PositiveIntegerField(default=1)
    results_found = models.PositiveIntegerField(default=0)
    last_searched = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-count']
        verbose_name = 'Search Query'
        verbose_name_plural = 'Search Queries'

    def __str__(self):
        return f"{self.term} ({self.count})"


# ════════════════════════════════════════════════════════════
# 2. admin.py — ADD (agar admin.py use karte ho; warna skip,
#    Dashboard se bhi dekh sakte ho baad mein)
# ════════════════════════════════════════════════════════════

# from .models import SearchQuery
#
# @admin.register(SearchQuery)
# class SearchQueryAdmin(admin.ModelAdmin):
#     list_display = ('term', 'count', 'results_found', 'last_searched')
#     search_fields = ('term',)
#     ordering = ('-count',)

# ════════════════════════════════════════════════════════════
# 1. models.py — ADD at the end (TaxBuddyApp/models.py)
# ════════════════════════════════════════════════════════════

from django.utils.text import slugify  # (agar upar already hai to dobara nahi)


class Instrument(models.Model):
    """SRO / Circular / Notification Tracker — Product Bible Item #3."""

    TYPE_CHOICES = [
        ('sro', 'SRO'),
        ('circular', 'Circular'),
        ('notification', 'Notification'),
    ]
    STATUTE_CHOICES = [
        ('income_tax', 'Income Tax'),
        ('sales_tax', 'Sales Tax'),
        ('fed', 'Federal Excise'),
        ('customs', 'Customs'),
    ]

    instrument_type = models.CharField(max_length=20, choices=TYPE_CHOICES, default='sro', db_index=True)
    number = models.CharField(max_length=100, unique=True,
                              help_text='e.g. SRO 350(I)/2024 or Circular No. 3 of 2025')
    slug = models.SlugField(max_length=140, unique=True, blank=True)
    statute = models.CharField(max_length=20, choices=STATUTE_CHOICES, db_index=True)

    issue_date = models.DateField(db_index=True)
    effective_date = models.DateField(null=True, blank=True,
                                      help_text='Blank = same as issue date')

    subject = models.CharField(max_length=300,
                               help_text='One-line: what this instrument is about')
    summary = models.TextField(
        help_text='Plain-English: what changed, in simple words (150-300 words)')
    who_affected = models.TextField(
        blank=True, help_text='Who does this apply to — e.g. property buyers, exporters, retailers')
    old_rule = models.TextField(blank=True, help_text='Position BEFORE this instrument')
    new_rule = models.TextField(blank=True, help_text='Position AFTER this instrument')

    related_sections = models.CharField(
        max_length=300, blank=True,
        help_text='Comma-separated: 236C, 236K, 7E')
    pdf = models.FileField(upload_to='instruments/', blank=True, null=True,
                           help_text='Official PDF (recommended — FBR links break)')
    fbr_link = models.URLField(blank=True, help_text='Official FBR page (optional backup)')
    related_blog = models.ForeignKey('Blog', on_delete=models.SET_NULL, null=True, blank=True,
                                     related_name='instruments',
                                     help_text='Detailed analysis article (optional)')

    is_active = models.BooleanField(default=True)
    view_count = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-issue_date']
        indexes = [models.Index(fields=['instrument_type', 'statute', '-issue_date'])]

    def __str__(self):
        return self.number

    def save(self, *args, **kwargs):
        if not self.slug:
            cleaned = self.number.replace('(', '-').replace(')', '-').replace('/', '-').replace('.', '-')
            self.slug = slugify(cleaned)
        if not self.effective_date:
            self.effective_date = self.issue_date
        super().save(*args, **kwargs)

    @property
    def sections_list(self):
        return [s.strip() for s in self.related_sections.split(',') if s.strip()]


class Subscriber(models.Model):
    """Newsletter list — SRO alerts + deadline digest (Product Bible Item #5 base)."""
    email = models.EmailField(unique=True)
    is_active = models.BooleanField(default=True)
    source = models.CharField(max_length=50, default='sro_page')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return self.email


# ════════════════════════════════════════════════════════════
# 2. admin.py — ADD (optional, cpanel bhi hai)
# ════════════════════════════════════════════════════════════
#
# from .models import Instrument, Subscriber
#
# @admin.register(Instrument)
# class InstrumentAdmin(admin.ModelAdmin):
#     list_display = ('number', 'instrument_type', 'statute', 'issue_date', 'is_active', 'view_count')
#     list_filter = ('instrument_type', 'statute', 'is_active')
#     search_fields = ('number', 'subject', 'summary')
#     prepopulated_fields = {}
#
# @admin.register(Subscriber)
# class SubscriberAdmin(admin.ModelAdmin):
#     list_display = ('email', 'is_active', 'source', 'created_at')
#     search_fields = ('email',)

# ════════════════════════════════════════════════════════════
# 1. models.py — ADD at the end (TaxBuddyApp/models.py)
# (slugify import Instrument wale kaam mein already add ho chuka)
# ════════════════════════════════════════════════════════════

class GlossaryTerm(models.Model):
    """Tax Glossary — Product Bible Item #4 (Investopedia playbook)."""

    term = models.CharField(max_length=120, unique=True,
                            help_text='e.g. Minimum Tax, ATL, Further Tax')
    slug = models.SlugField(max_length=140, unique=True, blank=True)
    short_meaning = models.CharField(
        max_length=300,
        help_text='1-2 line simple definition — yahi AI engines quote karte hain')
    explanation = models.TextField(
        help_text='Detailed simple-English explanation (100-250 words)')
    legal_definition = models.TextField(
        blank=True, help_text='Statute ki exact/paraphrased definition (optional)')
    section_ref = models.CharField(
        max_length=150, blank=True,
        help_text='e.g. Section 113, Income Tax Ordinance 2001')
    example = models.TextField(
        blank=True, help_text='Practical example with Rs figures')
    related_terms = models.CharField(
        max_length=300, blank=True,
        help_text='Comma-separated terms: FTR, Withholding Tax')
    related_url = models.CharField(
        max_length=200, blank=True,
        help_text='Related calculator/guide path e.g. /SalaryCalculator/')
    related_url_label = models.CharField(
        max_length=100, blank=True,
        help_text='Button text e.g. Try the Salary Calculator')
    related_blog = models.ForeignKey('Blog', on_delete=models.SET_NULL,
                                     null=True, blank=True,
                                     related_name='glossary_terms')

    is_active = models.BooleanField(default=True)
    view_count = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['term']

    def __str__(self):
        return self.term

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.term)
        super().save(*args, **kwargs)

    @property
    def first_letter(self):
        return self.term[0].upper() if self.term else '#'

    @property
    def related_terms_list(self):
        return [t.strip() for t in self.related_terms.split(',') if t.strip()]



# ════════════════════════════════════════════════════════════════
#  KARACHI FBR FMV CALCULATOR  — ADD at the end of TaxBuddyApp/models.py
#  Source: S.R.O. 1724(I)/2024  +  S.R.O. 144(I)/2025
# ════════════════════════════════════════════════════════════════
from decimal import Decimal
# (models, timezone already imported at top of models.py)

RATE_FIELDS = [
    'residential_open_rate', 'residential_builtup_rate',
    'commercial_open_rate', 'commercial_builtup_rate',
    'flat_rate', 'industrial_open_rate', 'industrial_builtup_rate',
]

# maps engine keys  <->  model fields
ENGINE_KEY_MAP = {
    'residential_open':    'residential_open_rate',
    'residential_builtup': 'residential_builtup_rate',
    'commercial_open':     'commercial_open_rate',
    'commercial_builtup':  'commercial_builtup_rate',
    'flats':               'flat_rate',
    'industrial_open':     'industrial_open_rate',
    'industrial_builtup':  'industrial_builtup_rate',
}


class PropertyFMVRateVersion(models.Model):
    """A single FBR valuation notification/version for a city.
    Adding a future notification = create a new version + its areas;
    the calculator logic never changes."""
    STATUS_CHOICES = [
        ('active', 'Active'),
        ('superseded', 'Superseded'),
        ('draft', 'Draft'),
    ]
    version_name        = models.CharField(max_length=120, unique=True,
                            help_text='e.g. Karachi 2024-25 (SRO 1724)')
    city                = models.CharField(max_length=60, default='Karachi', db_index=True)
    notification_number = models.CharField(max_length=120,
                            help_text='e.g. S.R.O. 1724(I)/2024')
    amendment_number    = models.CharField(max_length=120, blank=True,
                            help_text='e.g. S.R.O. 144(I)/2025')
    notification_date   = models.DateField()
    effective_from      = models.DateField()
    effective_to        = models.DateField(null=True, blank=True,
                            help_text='Blank = still in force')
    status              = models.CharField(max_length=20, choices=STATUS_CHOICES,
                            default='draft', db_index=True)
    notes               = models.TextField(blank=True)
    is_active           = models.BooleanField(default=True)
    created_at          = models.DateTimeField(auto_now_add=True)
    updated_at          = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'fmv_rate_versions'
        ordering = ['-effective_from']
        verbose_name = 'FMV Rate Version'

    def __str__(self):
        return f"{self.version_name} ({self.status})"

    @property
    def legal_basis(self):
        base = f"{self.notification_number} dated {self.notification_date:%d %B %Y}"
        if self.amendment_number:
            base += f", as amended by {self.amendment_number}"
        return base


class PropertyFMVArea(models.Model):
    """One row of the FBR Karachi valuation table (per version).
    Rate fields are NULLABLE — a null means the rate was blank / '-' /
    'N/A' in the source (preserved distinctly from a real 0).
    `rate_markers` records which nulls were explicit 'N/A' vs blank."""
    version = models.ForeignKey(PropertyFMVRateVersion, on_delete=models.CASCADE,
                                related_name='areas')
    fbr_no    = models.IntegerField(null=True, blank=True,
                            help_text="Serial no. in the FBR notification")
    city      = models.CharField(max_length=60, default='Karachi', db_index=True)
    area_name = models.CharField(max_length=300, db_index=True,
                            help_text='Exact FBR area description — do NOT normalise')

    residential_open_rate    = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    residential_builtup_rate = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    commercial_open_rate     = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    commercial_builtup_rate  = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    flat_rate                = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    industrial_open_rate     = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    industrial_builtup_rate  = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)

    rate_markers = models.JSONField(default=dict, blank=True,
                            help_text="{'industrial_open_rate':'na'} for explicit N/A cells")
    is_flagged   = models.BooleanField(default=False,
                            help_text='Source column mapping ambiguous — verify before relying on it')
    is_dha       = models.BooleanField(default=False,
                            help_text='Area qualifies for the DHA Khayaban +15% rule (p)')
    notes        = models.TextField(blank=True)
    created_at   = models.DateTimeField(auto_now_add=True)
    updated_at   = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'fmv_areas'
        ordering = ['version', 'area_name']
        verbose_name = 'FMV Area Rate'
        unique_together = [('version', 'area_name')]
        indexes = [
            models.Index(fields=['version', 'area_name']),
            models.Index(fields=['city']),
        ]

    def __str__(self):
        return f"{self.area_name} [{self.version.version_name}]"

    # ── helpers used by the engine / API ────────────────────────
    def rates_dict(self):
        """Return {engine_key: Decimal|None} for calculate_fmv()."""
        return {ek: getattr(self, mf) for ek, mf in ENGINE_KEY_MAP.items()}

    def available_types(self):
        """Which property categories can actually be valued here."""
        r = self.rates_dict()
        types = []
        if r['residential_open'] is not None:
            types += ['residential_open', 'amenity', 'mixed']
        if r['residential_builtup'] is not None:
            types.append('residential_builtup')
        if r['flats'] is not None:
            types.append('flat')
        if r['commercial_open'] is not None:
            types.append('commercial_open')
        if r['commercial_builtup'] is not None:
            types.append('commercial_builtup')
        if r['industrial_open'] is not None:
            types.append('industrial_open')
        if r['industrial_builtup'] is not None:
            types.append('industrial_builtup')
        return sorted(set(types))


class PropertyFMVRule(models.Model):
    """Depreciation / adjustment rules layer (S.R.O. 144(I)/2025).
    The engine ships with these values built-in for determinism; this
    table makes them visible and editable from admin/cpanel, and lets a
    future notification override them per version."""
    ADJ_TYPES = [
        ('reduction_pct', 'Percentage Reduction'),
        ('increase_pct',  'Percentage Increase'),
        ('factor_pct',    'Percentage Factor of another value'),
        ('set_open_plot', 'Set to Open-Plot Value'),
        ('note',          'Informational / Definition'),
    ]
    PROPERTY_TYPES = [
        ('residential_open', 'Residential Open Plot'),
        ('residential_builtup', 'Residential Built-up'),
        ('flat', 'Flat / Apartment'),
        ('commercial_open', 'Commercial Open Plot'),
        ('commercial_builtup', 'Commercial Built-up'),
        ('industrial_open', 'Industrial Open Plot'),
        ('industrial_builtup', 'Industrial Built-up'),
        ('amenity', 'Amenity Plot'),
        ('mixed', 'Mixed Purpose'),
        ('all', 'All / General'),
    ]
    version    = models.ForeignKey(PropertyFMVRateVersion, on_delete=models.CASCADE,
                        null=True, blank=True, related_name='rules',
                        help_text='Blank = applies to all versions')
    rule_code  = models.CharField(max_length=10, help_text="SRO clause e.g. m, n, o, p, q, r, c, k, f")
    property_type = models.CharField(max_length=30, choices=PROPERTY_TYPES, default='all')
    rule_name  = models.CharField(max_length=200)
    min_age    = models.IntegerField(null=True, blank=True, help_text='Age band lower bound (exclusive)')
    max_age    = models.IntegerField(null=True, blank=True, help_text='Age band upper bound (inclusive); blank = no limit')
    adjustment_type = models.CharField(max_length=20, choices=ADJ_TYPES)
    adjustment_percentage = models.DecimalField(max_digits=6, decimal_places=2, null=True, blank=True)
    description = models.TextField(blank=True)
    effective_from = models.DateField(null=True, blank=True)
    effective_to   = models.DateField(null=True, blank=True)
    is_active   = models.BooleanField(default=True)
    sort_order  = models.PositiveSmallIntegerField(default=0)

    class Meta:
        db_table = 'fmv_rules'
        ordering = ['property_type', 'sort_order', 'rule_code']
        verbose_name = 'FMV Rule'

    def __str__(self):
        return f"[{self.rule_code}] {self.rule_name}"



class VerifiedAnswer(models.Model):
    """Sawal + jawab jo Umair ne check kiya — TaxBuddy Umair AI inhein pehle dekhta hai."""
    STATUS = [("draft", "Draft (not checked)"),
              ("verified", "Verified ✔ — AI uses this"),
              ("rejected", "Rejected ✘ — AI ignores")]

    golden_no = models.PositiveIntegerField(null=True, blank=True, unique=True,
                                            help_text="Row # in the Golden Set Excel")
    category = models.CharField(max_length=120, blank=True)
    scope = models.CharField(max_length=20, blank=True,
                             help_text="LAW-ITO, LAW-STA, DB-RATE, PROC, OUT-PROV ...")
    question = models.TextField()
    answer = models.TextField(help_text="Verified jawab (short, Roman Urdu ya English)")
    section_ref = models.CharField(max_length=200, blank=True,
                                   help_text="e.g. Section 236K, ITO 2001")
    key_points = models.TextField(blank=True, help_text="Test runner checks these points")
    status = models.CharField(max_length=10, choices=STATUS, default="draft", db_index=True)
    last_test = models.CharField(max_length=10, blank=True, help_text="PASS / FAIL from ai_test")
    last_test_note = models.TextField(blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["golden_no", "id"]
        verbose_name = "AI verified answer"
        verbose_name_plural = "AI verified answers"

    def __str__(self):
        return f"#{self.golden_no or self.pk} {self.question[:70]}"


class AIUsage(models.Model):
    """One row per TaxBuddy Umair AI answer — tokens, cost and speed (Phase 0).
    Stores no question text, IP or session key: only hashes and a length."""
    created = models.DateTimeField(auto_now_add=True, db_index=True)
    endpoint = models.CharField(max_length=20, db_index=True)        # chat_stream / chat_api / smart_calc
    model = models.CharField(max_length=60)
    status = models.CharField(max_length=20, default="ok", db_index=True)  # ok / error / stopped
    session_hash = models.CharField(max_length=24, blank=True, db_index=True)
    ip_hash = models.CharField(max_length=24, blank=True, db_index=True)
    question_chars = models.PositiveIntegerField(default=0)
    input_tokens = models.PositiveIntegerField(default=0)
    output_tokens = models.PositiveIntegerField(default=0)
    cache_write_tokens = models.PositiveIntegerField(default=0)
    cache_read_tokens = models.PositiveIntegerField(default=0)
    api_calls = models.PositiveSmallIntegerField(default=0)
    cost_usd = models.DecimalField(max_digits=10, decimal_places=6, default=0)
    tools = models.CharField(max_length=500, blank=True)
    latency_ms = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["-created"]
        verbose_name = "AI usage"
        verbose_name_plural = "AI usage"

    @property
    def total_tokens(self):
        return self.input_tokens + self.output_tokens + self.cache_write_tokens + self.cache_read_tokens

    def __str__(self):
        return f"{self.created:%Y-%m-%d %H:%M} {self.endpoint} {self.status} ${self.cost_usd}"


# models.py ke END me paste karein (AIUsage server pe pehle se hai — usko dobara mat daalna)

class AIConversation(models.Model):
    """A TaxBuddy Umair AI chat (Phase 1). Owned by a browser (hashed cookie id),
    no login needed. Soft-deleted chats are purged by `manage.py ai_cleanup`."""
    owner = models.CharField(max_length=32, db_index=True)       # hashed browser id
    cid = models.CharField(max_length=40)                         # chat id made by the browser
    title = models.CharField(max_length=120, default="New chat")
    created = models.DateTimeField(auto_now_add=True)
    updated = models.DateTimeField(auto_now=True, db_index=True)
    share_token = models.CharField(max_length=32, null=True, blank=True, unique=True)
    is_deleted = models.BooleanField(default=False, db_index=True)
    facts = models.TextField(blank=True, default="")

    class Meta:
        unique_together = [("owner", "cid")]
        ordering = ["-updated"]
        verbose_name = "AI conversation"
        verbose_name_plural = "AI conversations"

    def __str__(self):
        return self.title


class AIMessage(models.Model):
    """One message in an AIConversation. Stored text has CNIC / NTN masked."""
    ROLE = [("user", "User"), ("assistant", "Assistant")]
    conversation = models.ForeignKey(AIConversation, on_delete=models.CASCADE, related_name="messages")
    role = models.CharField(max_length=10, choices=ROLE)
    content = models.TextField()
    sources = models.TextField(blank=True, default="")             # JSON list of {label, url}
    status = models.CharField(max_length=10, default="ok")         # ok / stopped / error
    imported = models.BooleanField(default=False)                  # copied from old browser storage
    feedback = models.SmallIntegerField(default=0, db_index=True)  # 1 = 👍, -1 = 👎
    feedback_note = models.CharField(max_length=500, blank=True)
    feedback_at = models.DateTimeField(null=True, blank=True)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["id"]
        verbose_name = "AI message"
        verbose_name_plural = "AI messages"

    def __str__(self):
        return f"{self.role}: {self.content[:60]}"

# models.py ke END me paste karein. Phir: makemigrations + migrate

class AIEvalRun(models.Model):
    """One run of `manage.py ai_test` (Golden Set exam) — the accuracy trend for TaxBuddy Umair AI."""
    created = models.DateTimeField(auto_now_add=True, db_index=True)
    model = models.CharField(max_length=60)
    scope = models.CharField(max_length=40, blank=True, default="")
    total = models.PositiveIntegerField(default=0)
    passed = models.PositiveIntegerField(default=0)
    score = models.DecimalField(max_digits=5, decimal_places=1, default=0)
    no_tool = models.PositiveIntegerField(default=0)
    cost_usd = models.DecimalField(max_digits=10, decimal_places=4, default=0)
    details = models.TextField(blank=True, default="")      # JSON: [{"no", "scope", "result", "reason", "tools"}]
    note = models.CharField(max_length=200, blank=True, default="")

    class Meta:
        ordering = ["-created"]
        verbose_name = "AI test run"

    def __str__(self):
        return f"{self.created:%Y-%m-%d %H:%M} · {self.model} · {self.passed}/{self.total} ({self.score}%)"