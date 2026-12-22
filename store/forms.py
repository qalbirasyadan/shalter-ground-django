"""Django forms for Shalter Ground."""
from django import forms
from .models import Career, Category, Menu, News, Page, Product, Promo, User


class RegisterForm(forms.Form):
    name = forms.CharField(max_length=255)
    email = forms.EmailField()
    password = forms.CharField(min_length=6, widget=forms.PasswordInput)
    password_confirmation = forms.CharField(min_length=6, widget=forms.PasswordInput)

    def clean_email(self):
        email = self.cleaned_data['email'].lower().strip()
        if User.objects.filter(email=email).exists():
            raise forms.ValidationError('Email already registered.')
        return email

    def clean(self):
        cleaned = super().clean()
        pw = cleaned.get('password')
        pw_conf = cleaned.get('password_confirmation')
        if pw and pw_conf and pw != pw_conf:
            self.add_error('password_confirmation', 'Password confirmation does not match.')
        return cleaned


class ProductForm(forms.ModelForm):
    class Meta:
        model = Product
        fields = ['name', 'description', 'price', 'stock', 'category', 'availability', 'image']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['availability'].required = False


class CategoryForm(forms.ModelForm):
    class Meta:
        model = Category
        fields = ['name']

    def clean_name(self):
        name = self.cleaned_data['name'].strip()
        qs = Category.objects.filter(name__iexact=name)
        if self.instance and self.instance.pk:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise forms.ValidationError('Category name already exists.')
        return name


class MenuForm(forms.ModelForm):
    class Meta:
        model = Menu
        fields = ['title', 'url', 'parent', 'order', 'is_active']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['url'].required = False
        self.fields['parent'].required = False
        self.fields['order'].required = False


class PageForm(forms.ModelForm):
    class Meta:
        model = Page
        fields = ['title', 'slug', 'content', 'is_active']


class NewsForm(forms.ModelForm):
    class Meta:
        model = News
        fields = ['title', 'content', 'image', 'is_published']


class CareerForm(forms.ModelForm):
    class Meta:
        model = Career
        fields = ['title', 'type', 'location', 'description', 'is_active']


class PromoForm(forms.ModelForm):
    class Meta:
        model = Promo
        fields = ['code', 'description', 'discount_percentage', 'valid_until']
