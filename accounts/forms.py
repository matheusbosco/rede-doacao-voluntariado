"""Valida o cadastro de contas usando as regras de senha do Django e a checagem de e-mail."""
from django import forms
from django.contrib.auth.forms import UserCreationForm

from .models import User


class CadastroForm(UserCreationForm):
    """Recebe os dados da conta e herda do Django a validação e a confirmação da senha."""
    class Meta:
        """Configura o ModelForm: liga o formulário a User e escolhe os campos de cadastro."""
        model = User
        fields = ("first_name", "last_name", "username", "email")

    def clean_email(self):
        """Normaliza o e-mail e recusa outro cadastro com o mesmo endereço, sem distinguir
        maiúsculas."""
        email = self.cleaned_data["email"].strip().lower()
        # __iexact compara o endereço inteiro sem diferenciar letras maiúsculas e minúsculas.
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("Já existe uma conta com este e-mail.")
        return email
