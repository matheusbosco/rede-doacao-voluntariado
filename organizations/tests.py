"""Testa cadastro, visibilidade, edição e análise de ONGs nas telas, nos serviços e no banco."""
from unittest.mock import patch

from django.db import IntegrityError, transaction
from django.db.models.deletion import ProtectedError
from django.forms.models import model_to_dict
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import User

from .forms import OngForm
from .models import Ong
from .services import ConflitoEstado, analisar_ong, reenviar_ong


def dados_ong(**alteracoes):
    """Monta um perfil válido com endereço fictício e permite substituir campos em cada cenário."""
    dados = {
        "nome": "Amigos da Praça", "descricao": "Apoio à comunidade", "causa": "Educação",
        "cnpj": "", "email_contato": "contato@example.org", "telefone": "", "site": "",
        "cep": "01001-000", "logradouro": "Praça da Sé", "numero": "10", "complemento": "",
        "bairro": "Sé", "cidade": "São Paulo", "uf": "SP",
        "instrucoes_recebimento": "Recebemos de segunda a sexta.",
    }
    dados.update(alteracoes)
    return dados


class OngTests(TestCase):
    # O decorator prepara estes dados na classe; TestCase isola as alterações feitas por cada teste.
    """Confere quem pode ver e alterar a ONG e quais mudanças exigem nova análise."""
    @classmethod
    def setUpTestData(cls):
        """Cria dois usuários, um membro da equipe e uma ONG pendente para os cenários."""
        cls.dono = User.objects.create_user("dono", "responsavel@example.org")
        cls.outro = User.objects.create_user("outro", "outro@example.org")
        cls.admin = User.objects.create_user("equipe", "equipe@example.org", is_staff=True)
        cls.ong = Ong.objects.create(responsavel=cls.dono, **dados_ong(cep="01001000", cnpj="12345678000190"))

    def aprovar(self):
        """Atualiza a ONG do teste com o resultado da aprovação feita pelo serviço."""
        self.ong = analisar_ong(self.ong.pk, self.admin, "aprovar")

    def editar(self, **alteracoes):
        """Autentica o dono e envia os campos atuais da ONG com as alterações do cenário."""
        dados = model_to_dict(self.ong, fields=OngForm.Meta.fields)
        dados.update(alteracoes)
        self.client.force_login(self.dono)
        return self.client.post(reverse("ong-editar", args=[self.ong.pk]), dados)

    def test_lista_publica_so_mostra_aprovadas(self):
        """Confere que ONGs pendentes e recusadas não aparecem na lista pública."""
        pendente = Ong.objects.create(responsavel=self.outro, **dados_ong(nome="ONG pendente", cep="01001000"))
        self.aprovar()
        resposta = self.client.get(reverse("ong-lista"))
        self.assertContains(resposta, self.ong.nome)
        self.assertNotContains(resposta, pendente.nome)
        analisar_ong(pendente.pk, self.admin, "recusar", "Dados incompletos")
        self.assertNotContains(self.client.get(reverse("ong-lista")), pendente.nome)

    def test_lista_respeita_cada_filtro(self):
        """Confere resultados e listas vazias nas buscas por texto e localização."""
        self.aprovar()
        filtros = (
            {"q": "amigos"}, {"q": "COMUNIDADE"}, {"q": "educação"},
            {"cidade": "paulo"}, {"bairro": "sé"}, {"uf": "SP"},
            {"q": "amigos", "cidade": "São", "bairro": "Sé", "uf": "SP"},
        )
        for filtro in filtros:
            with self.subTest(filtro=filtro):
                resposta = self.client.get(reverse("ong-lista"), filtro)
                self.assertEqual(list(resposta.context["pagina"]), [self.ong])
        for filtro in ({"q": "ausente"}, {"cidade": "Brasília"}, {"bairro": "Centro"}, {"uf": "DF"}):
            with self.subTest(filtro=filtro):
                resposta = self.client.get(reverse("ong-lista"), filtro)
                self.assertEqual(list(resposta.context["pagina"]), [])
                self.assertContains(resposta, "Nenhum resultado para estes filtros")
                self.assertContains(resposta, "Limpar filtros")

    def test_filtro_invalido_mostra_erro_e_lista_vazia(self):
        """Confere que UF inválida ou busca longa mostra erro e não devolve ONGs."""
        self.aprovar()
        for filtro, campo in (({"uf": "XX"}, "uf"), ({"q": "a" * 101}, "q")):
            with self.subTest(filtro=filtro):
                resposta = self.client.get(reverse("ong-lista"), filtro)
                self.assertTrue(resposta.context["form"].errors[campo])
                self.assertEqual(list(resposta.context["pagina"]), [])
                self.assertContains(resposta, 'role="alert"')

    def test_lista_ordena_e_pagina_em_20_preservando_filtros(self):
        """Confere ordem por nome, páginas de 20 ONGs e preservação da UF nos links."""
        self.aprovar()
        for indice in range(21):
            usuario = User.objects.create_user(f"dono{indice}", f"dono{indice}@example.org")
            Ong.objects.create(
                responsavel=usuario, **dados_ong(nome=f"Grupo {indice:02}", cep="01001000"),
                status=Ong.Status.APROVADA, analisada_por=self.admin, analisada_em=timezone.now(),
            )
        resposta = self.client.get(reverse("ong-lista"), {"uf": "SP"})
        pagina = resposta.context["pagina"]
        self.assertEqual(len(pagina), 20)
        self.assertEqual(pagina.paginator.count, 22)
        self.assertEqual(pagina[0].nome, "Amigos da Praça")
        self.assertContains(resposta, "uf=SP&amp;page=2")
        segunda = self.client.get(reverse("ong-lista"), {"uf": "SP", "page": 2})
        self.assertEqual(len(segunda.context["pagina"]), 2)

    def test_detalhe_pendente_so_dono_e_staff(self):
        """Confere que só o responsável e a equipe podem abrir uma ONG pendente."""
        url = reverse("ong-detalhe", args=[self.ong.pk])
        self.assertEqual(self.client.get(url).status_code, 404)
        for usuario, status in ((self.outro, 404), (self.dono, 200), (self.admin, 200)):
            with self.subTest(usuario=usuario.username):
                self.client.force_login(usuario)
                self.assertEqual(self.client.get(url).status_code, status)

    def test_detalhe_publico_nao_expoe_cnpj_ou_email_do_responsavel(self):
        """Confere o contato público e a restrição do CNPJ ao dono e à equipe."""
        self.aprovar()
        url = reverse("ong-detalhe", args=[self.ong.pk])
        resposta = self.client.get(url)
        self.assertEqual(resposta.status_code, 200)
        self.assertNotContains(resposta, self.ong.cnpj)
        self.assertNotContains(resposta, self.dono.email)
        self.assertContains(resposta, self.ong.email_contato)
        self.assertContains(resposta, "Aprovação não garante idoneidade; confira as informações")
        self.client.force_login(self.outro)
        self.assertNotContains(self.client.get(url), self.ong.cnpj)
        for usuario in (self.dono, self.admin):
            self.client.force_login(usuario)
            self.assertContains(self.client.get(url), self.ong.cnpj)

    def test_criar_ong_pendente_com_responsavel_certo(self):
        """Confere normalização dos dados e uso do responsável e do estado definidos pelo servidor."""
        self.client.force_login(self.outro)
        resposta = self.client.post(reverse("ong-nova"), dados_ong(
            responsavel=self.dono.pk, status="aprovada", uf="sp", cnpj="98.765.432/0001-10",
        ))
        ong = Ong.objects.get(responsavel=self.outro)
        self.assertRedirects(resposta, reverse("ong-detalhe", args=[ong.pk]), fetch_redirect_response=False)
        self.assertEqual(ong.status, Ong.Status.PENDENTE)
        self.assertEqual(ong.cep, "01001000")
        self.assertEqual(ong.cnpj, "98765432000110")
        self.assertEqual(ong.uf, "SP")
        self.assertIsNone(ong.analisada_por)
        self.assertContains(self.client.get(resposta.url), "Ela fica em análise")

    def test_segunda_ong_do_usuario_e_bloqueada(self):
        """Confere que tentar outro cadastro encaminha à edição da ONG já existente."""
        self.client.force_login(self.dono)
        for metodo in (self.client.get, self.client.post):
            resposta = metodo(reverse("ong-nova"), dados_ong())
            self.assertRedirects(resposta, reverse("ong-editar", args=[self.ong.pk]))
        self.assertEqual(Ong.objects.filter(responsavel=self.dono).count(), 1)

    def test_cadastro_exige_login(self):
        """Confere que o cadastro de ONG encaminha visitantes ao login com retorno."""
        url = reverse("ong-nova")
        self.assertRedirects(self.client.get(url), f"{reverse('login')}?next={url}")

    def test_outro_usuario_nao_edita_nem_exclui(self):
        """Confere que ações de terceiros respondem 404 sem alterar ou excluir a ONG."""
        self.client.force_login(self.outro)
        self.assertEqual(self.client.get(reverse("ong-editar", args=[self.ong.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse("ong-editar", args=[self.ong.pk]), dados_ong()).status_code, 404)
        self.assertEqual(self.client.post(reverse("ong-excluir", args=[self.ong.pk])).status_code, 404)
        self.assertTrue(Ong.objects.filter(pk=self.ong.pk).exists())

    def test_editar_identificacao_ou_endereco_volta_para_pendente(self):
        """Confere que mudar identificação ou endereço retira a aprovação e limpa a análise."""
        alteracoes = {
            "nome": "Novo nome", "cnpj": "98765432000110", "cep": "70000000",
            "logradouro": "Rua Nova", "numero": "11", "complemento": "Sala 1",
            "bairro": "Centro", "cidade": "Brasília", "uf": "DF",
        }
        for campo, valor in alteracoes.items():
            with self.subTest(campo=campo):
                self.aprovar()
                resposta = self.editar(**{campo: valor})
                self.assertEqual(resposta.status_code, 302)
                self.ong.refresh_from_db()
                self.assertEqual(self.ong.status, Ong.Status.PENDENTE)
                self.assertIsNone(self.ong.analisada_por)
                self.assertIsNone(self.ong.analisada_em)
                self.assertEqual(self.ong.motivo_analise, "")

    def test_editar_descricao_contato_site_e_instrucoes_mantem_aprovacao(self):
        """Confere que mudar apresentação, contato e instruções preserva a análise anterior."""
        self.aprovar()
        data_analise = self.ong.analisada_em
        resposta = self.editar(
            descricao="Nova descrição", email_contato="novo@example.org", telefone="11999999999",
            site="https://example.org", instrucoes_recebimento="Aos sábados", causa="Saúde",
        )
        self.assertEqual(resposta.status_code, 302)
        self.ong.refresh_from_db()
        self.assertEqual(self.ong.status, Ong.Status.APROVADA)
        self.assertEqual(self.ong.descricao, "Nova descrição")
        self.assertEqual(self.ong.analisada_em, data_analise)

    def test_editar_apenas_formatacao_de_cep_cnpj_e_uf_mantem_aprovacao(self):
        """Confere que pontuação e capitalização equivalentes não exigem nova análise."""
        self.aprovar()
        self.assertEqual(self.editar(cep="01001-000", cnpj="12.345.678/0001-90", uf="sp").status_code, 302)
        self.ong.refresh_from_db()
        self.assertEqual(self.ong.status, Ong.Status.APROVADA)

    def test_excluir_so_por_post_e_pelo_dono(self):
        """Confere que o responsável pode excluir sua ONG por POST, enquanto GET é recusado."""
        self.client.force_login(self.dono)
        url = reverse("ong-excluir", args=[self.ong.pk])
        self.assertEqual(self.client.get(url).status_code, 405)
        self.assertRedirects(self.client.post(url), reverse("painel"))
        self.assertFalse(Ong.objects.filter(pk=self.ong.pk).exists())

    def test_exclusao_com_dependencias_mostra_mensagem(self):
        """Confere que uma dependência impede a exclusão e produz uma mensagem de tela."""
        self.client.force_login(self.dono)
        with patch("organizations.models.Ong.delete", side_effect=ProtectedError("Dependência", [self.ong])):
            resposta = self.client.post(reverse("ong-excluir", args=[self.ong.pk]), follow=True)
        self.assertContains(resposta, "há dependências vinculadas")
        self.assertTrue(Ong.objects.filter(pk=self.ong.pk).exists())

    def test_staff_aprova(self):
        """Confere que a aprovação pela equipe grava estado, analista e data."""
        self.client.force_login(self.admin)
        resposta = self.client.post(reverse("admin-ong-analise", args=[self.ong.pk]), {"decisao": "aprovar"})
        self.assertRedirects(resposta, reverse("admin-ong-fila"))
        self.ong.refresh_from_db()
        self.assertEqual(self.ong.status, Ong.Status.APROVADA)
        self.assertEqual(self.ong.analisada_por, self.admin)
        self.assertIsNotNone(self.ong.analisada_em)

    def test_staff_recusa_com_motivo(self):
        """Confere que a recusa retira espaços do motivo e o apresenta ao responsável."""
        self.client.force_login(self.admin)
        resposta = self.client.post(reverse("admin-ong-analise", args=[self.ong.pk]), {
            "decisao": "recusar", "motivo": "  Falta documentação  ",
        })
        self.assertRedirects(resposta, reverse("admin-ong-fila"))
        self.ong.refresh_from_db()
        self.assertEqual(self.ong.status, Ong.Status.RECUSADA)
        self.assertEqual(self.ong.motivo_analise, "Falta documentação")
        self.client.force_login(self.dono)
        self.assertContains(self.client.get(reverse("ong-detalhe", args=[self.ong.pk])), "Motivo da recusa: Falta documentação")

    def test_recusar_sem_motivo_falha_sem_alterar(self):
        """Confere que recusa com motivo vazio mantém a ONG pendente e sem data de análise."""
        self.client.force_login(self.admin)
        resposta = self.client.post(reverse("admin-ong-analise", args=[self.ong.pk]), {
            "decisao": "recusar", "motivo": "  ",
        }, follow=True)
        self.assertContains(resposta, "Informe o motivo da recusa.")
        self.ong.refresh_from_db()
        self.assertEqual(self.ong.status, Ong.Status.PENDENTE)
        self.assertIsNone(self.ong.analisada_em)

    def test_decisao_invalida_e_motivo_longo_falham(self):
        """Confere que decisão desconhecida ou motivo longo não muda o estado pendente."""
        for decisao, motivo in (("outra", ""), ("recusar", "a" * 501)):
            with self.subTest(decisao=decisao), self.assertRaises(ValueError):
                analisar_ong(self.ong.pk, self.admin, decisao, motivo)
        self.ong.refresh_from_db()
        self.assertEqual(self.ong.status, Ong.Status.PENDENTE)

    def test_nao_staff_recebe_403_na_fila_e_analise(self):
        """Confere que visitantes e usuários comuns não acessam a fila nem analisam ONGs."""
        for usuario in (None, self.dono, self.outro):
            if usuario:
                self.client.force_login(usuario)
            with self.subTest(usuario=usuario):
                self.assertEqual(self.client.get(reverse("admin-ong-fila")).status_code, 403)
                self.assertEqual(self.client.post(reverse("admin-ong-analise", args=[self.ong.pk]), {"decisao": "aprovar"}).status_code, 403)
        with self.assertRaises(ValueError):
            analisar_ong(self.ong.pk, self.dono, "aprovar")

    def test_analisar_duas_vezes_nao_altera_segunda_vez(self):
        """Confere que uma segunda análise gera conflito e preserva os dados aprovados."""
        self.aprovar()
        antes = model_to_dict(self.ong)
        with self.assertRaises(ConflitoEstado):
            analisar_ong(self.ong.pk, self.admin, "recusar", "Outro motivo")
        self.client.force_login(self.admin)
        resposta = self.client.post(reverse("admin-ong-analise", args=[self.ong.pk]), {
            "decisao": "recusar", "motivo": "Outro motivo",
        }, follow=True)
        self.assertContains(resposta, "ONG já analisada")
        self.ong.refresh_from_db()
        self.assertEqual(model_to_dict(self.ong), antes)

    def test_fila_so_lista_pendentes(self):
        """Confere que a ONG desaparece da fila depois de aprovada."""
        self.client.force_login(self.admin)
        self.assertContains(self.client.get(reverse("admin-ong-fila")), self.ong.nome)
        self.aprovar()
        self.assertNotContains(self.client.get(reverse("admin-ong-fila")), self.ong.nome)

    def test_analise_so_aceita_post(self):
        """Confere que a rota administrativa de análise recusa GET."""
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(reverse("admin-ong-analise", args=[self.ong.pk])).status_code, 405)

    def test_reenviar_recusada_volta_a_pendente_so_pelo_dono(self):
        """Confere que só o dono reenvia por POST e que os dados da recusa são limpos."""
        analisar_ong(self.ong.pk, self.admin, "recusar", "Corrija os dados")
        url = reverse("ong-reenviar", args=[self.ong.pk])
        for usuario in (self.outro, self.admin):
            self.client.force_login(usuario)
            self.assertEqual(self.client.post(url).status_code, 404)
        self.client.force_login(self.dono)
        self.assertEqual(self.client.get(url).status_code, 405)
        self.assertRedirects(self.client.post(url), reverse("ong-detalhe", args=[self.ong.pk]))
        self.ong.refresh_from_db()
        self.assertEqual(self.ong.status, Ong.Status.PENDENTE)
        self.assertIsNone(self.ong.analisada_por)
        self.assertIsNone(self.ong.analisada_em)
        self.assertEqual(self.ong.motivo_analise, "")

    def test_reenviar_pendente_ou_aprovada_e_rejeitado(self):
        """Confere que o reenvio recusa ONGs pendentes ou aprovadas."""
        with self.assertRaises(ConflitoEstado):
            reenviar_ong(self.ong)
        self.aprovar()
        self.client.force_login(self.dono)
        resposta = self.client.post(reverse("ong-reenviar", args=[self.ong.pk]), follow=True)
        self.assertContains(resposta, "Somente ONGs recusadas")
        self.ong.refresh_from_db()
        self.assertEqual(self.ong.status, Ong.Status.APROVADA)

    def test_reenviar_verifica_estado_atual_do_banco(self):
        """Confere que uma instância antiga não consegue reenviar uma ONG já aprovada."""
        antiga = analisar_ong(self.ong.pk, self.admin, "recusar", "Corrija")
        reenviar_ong(antiga)
        analisar_ong(self.ong.pk, self.admin, "aprovar")
        with self.assertRaises(ConflitoEstado):
            reenviar_ong(antiga)
        self.ong.refresh_from_db()
        self.assertEqual(self.ong.status, Ong.Status.APROVADA)

    def test_minha_redireciona_para_detalhe_ou_cadastro(self):
        """Confere que Minha ONG leva ao perfil existente ou ao cadastro inicial."""
        self.client.force_login(self.dono)
        self.assertRedirects(self.client.get(reverse("ong-minha")), reverse("ong-detalhe", args=[self.ong.pk]))
        self.client.force_login(self.outro)
        self.assertRedirects(self.client.get(reverse("ong-minha")), reverse("ong-nova"))

    def test_painel_tem_links_da_ong_e_fila_para_staff(self):
        """Confere os links do painel conforme o usuário tenha ONG ou pertença à equipe."""
        self.client.force_login(self.dono)
        self.assertContains(self.client.get(reverse("painel")), "Minha ONG")
        self.client.force_login(self.outro)
        resposta = self.client.get(reverse("painel"))
        self.assertContains(resposta, "Cadastrar ONG")
        self.assertNotContains(resposta, reverse("admin-ong-fila"))
        self.client.force_login(self.admin)
        self.assertContains(self.client.get(reverse("painel")), reverse("admin-ong-fila"))

    def test_constraints_rejeitam_estados_inconsistentes(self):
        """Confere que o banco recusa combinações incoerentes de estado, analista, data e motivo."""
        estados = (
            {"status": "pendente", "analisada_por": self.admin},
            {"status": "pendente", "analisada_em": timezone.now()},
            {"status": "aprovada"},
            {"status": "aprovada", "analisada_por": self.admin},
            {"status": "aprovada", "analisada_em": timezone.now()},
            {"status": "recusada", "motivo_analise": "Motivo"},
            {"status": "recusada", "analisada_por": self.admin, "motivo_analise": "Motivo"},
            {"status": "recusada", "analisada_em": timezone.now(), "motivo_analise": "Motivo"},
            {"status": "recusada", "analisada_por": self.admin, "analisada_em": timezone.now()},
        )
        for estado in estados:
            with self.subTest(estado=estado), self.assertRaises(IntegrityError):
                with transaction.atomic():
                    Ong.objects.filter(pk=self.ong.pk).update(**estado)
        self.ong.refresh_from_db()
        self.assertEqual(self.ong.status, Ong.Status.PENDENTE)

    def test_cnpj_duplicado_rejeitado_no_cadastro(self):
        """Confere que formulário e banco rejeitam CNPJ já associado a outra ONG."""
        self.client.force_login(self.outro)
        resposta = self.client.post(reverse("ong-nova"), dados_ong(cnpj="12.345.678/0001-90"))
        self.assertEqual(resposta.status_code, 200)
        self.assertIn("cnpj", resposta.context["form"].errors)
        self.assertFalse(Ong.objects.filter(responsavel=self.outro).exists())
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Ong.objects.create(responsavel=self.outro, **dados_ong(cep="01001000", cnpj=self.ong.cnpj))

    def test_cnpj_vazio_duas_vezes_e_aceito_com_null(self):
        """Confere que várias ONGs sem CNPJ são aceitas e armazenam NULL nesse campo."""
        for usuario in (self.outro, self.admin):
            self.client.force_login(usuario)
            resposta = self.client.post(reverse("ong-nova"), dados_ong())
            self.assertEqual(resposta.status_code, 302)
            self.assertIsNone(Ong.objects.get(responsavel=usuario).cnpj)
        self.assertEqual(Ong.objects.filter(cnpj__isnull=True).count(), 2)

    def test_formulario_rejeita_cep_cnpj_uf_site_e_textos_invalidos(self):
        """Confere erros nos campos de endereço, CNPJ, site e textos acima do limite."""
        alteracoes = (
            ("cep", "123"), ("cnpj", "123"), ("cnpj", "abc"), ("uf", "XX"),
            ("site", "ftp://example.org"), ("descricao", "a" * 5001),
            ("instrucoes_recebimento", "a" * 2001),
        )
        for campo, valor in alteracoes:
            with self.subTest(campo=campo):
                form = OngForm(dados_ong(**{campo: valor}))
                self.assertFalse(form.is_valid())
                self.assertIn(campo, form.errors)

    def test_formulario_invalido_exibe_erros_e_consulta_cep(self):
        """Confere a mensagem de CEP inválido e os elementos acessíveis de consulta na tela."""
        self.client.force_login(self.outro)
        resposta = self.client.post(reverse("ong-nova"), dados_ong(cep="123"))
        self.assertContains(resposta, "Informe um CEP com 8 dígitos.")
        self.assertContains(resposta, "Consultar CEP")
        self.assertContains(resposta, 'aria-live="polite"')
        self.assertContains(resposta, 'for="id_cep"')

    def test_criar_exige_csrf(self):
        """Confere que cadastro de ONG sem CSRF responde 403 e não cria registro."""
        cliente = Client(enforce_csrf_checks=True)
        cliente.force_login(self.outro)
        self.assertEqual(cliente.post(reverse("ong-nova"), dados_ong()).status_code, 403)
        self.assertFalse(Ong.objects.filter(responsavel=self.outro).exists())
