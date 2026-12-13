"""
Client SOAP générique pour Sage X3 via CAdxWebServiceXmlCC.
WSDL: configured using SAGE_X3_URL
"""

import logging
import os
import xml.etree.ElementTree as ET
from typing import Any, Dict, List, Optional

from zeep import Client, Settings
from zeep.transports import Transport
from zeep.exceptions import Fault
import requests
from requests.auth import HTTPBasicAuth

logger = logging.getLogger("erp_copilot.soap")

class SageX3SoapClient:
    def __init__(
        self,
        base_url: str = "",
        username: str = "",
        password: str = "",
        timeout: int = 30
    ):
        self.base_url = (base_url or os.getenv("SAGE_X3_URL", "")).rstrip("/")
        self.username = username or os.getenv("SAGE_USER", "")
        self.password = password or os.getenv("SAGE_PASSWORD", "")
        if not (self.base_url and self.username and self.password):
            raise ValueError("Configure SAGE_X3_URL, SAGE_USER and SAGE_PASSWORD for an authorized test environment.")
        self.timeout = timeout

        self.wsdl_url = (
            f"{self.base_url}/soap-wsdl/syracuse/collaboration/syracuse/"
            f"CAdxWebServiceXmlCC?wsdl"
        )
        self.client = None
        self._init_client()

    def _init_client(self):
        session = requests.Session()
        session.auth = HTTPBasicAuth(self.username, self.password)
        session.headers.update({
            "Accept": "application/soap+xml, application/xml, text/xml"
        })

        transport = Transport(session=session, timeout=self.timeout)
        settings = Settings(strict=False, xml_huge_tree=True)

        try:
            logger.info(f"Chargement WSDL : {self.wsdl_url}")
            self.client = Client(
                wsdl=self.wsdl_url,
                transport=transport,
                settings=settings
            )
            logger.info("WSDL chargé avec succès")
        except Exception as e:
            logger.error(f"Impossible de charger le WSDL : {e}")
            raise

    def discover(self) -> Dict[str, Any]:
        if not self.client:
            return {}
        discovery = {}
        for service_name, service in self.client.wsdl.services.items():
            discovery[service_name] = {}
            for port_name, port in service.ports.items():
                methods = list(port.binding._operations.keys())
                discovery[service_name][port_name] = methods
        return discovery

    def _build_call_context(self, pool: str, lang: str = "FRA") -> Dict[str, Any]:
        return {
            "codeLang": lang,
            "poolAlias": pool,
            "poolId": "",
            "requestConfig": ""
        }

    def _execute(self, operation: str, pool: str, public_name: str, object_keys: Any, list_size: Optional[int] = None) -> Any:
        """
        Méthode privée centrale pour exécuter un appel SOAP, parser le statut et logguer.
        """
        call_context = self._build_call_context(pool)

        logger.info("=== SOAP REQUEST ===")
        logger.info(f"operation={operation}")
        logger.info(f"publicName={public_name}")
        logger.info(f"pool={pool}")
        logger.info(f"keys={object_keys}")
        if list_size is not None:
            logger.info(f"listSize={list_size}")
        logger.info("===================")

        try:
            if operation == "read":
                result = self.client.service.read(
                    callContext=call_context,
                    publicName=public_name,
                    objectKeys=object_keys
                )
            elif operation == "query":
                result = self.client.service.query(
                    callContext=call_context,
                    publicName=public_name,
                    objectKeys=object_keys,
                    listSize=list_size
                )
            else:
                raise ValueError(f"Opération {operation} non supportée.")

            # Extraction et log du résultat métier
            status = getattr(result, "status", None)
            status_code = getattr(result, "statusCode", None)
            messages_list = getattr(result, "messages", []) or []
            
            extracted_messages = []
            for m in messages_list:
                msg_text = getattr(m, "message", str(m))
                msg_type = getattr(m, "type", "INFO")
                extracted_messages.append(f"[{msg_type}] {msg_text}")

            logger.info("=== SOAP RESPONSE ===")
            logger.info(f"status={status}")
            logger.info(f"statusCode={status_code}")
            logger.info(f"messages={extracted_messages}")
            logger.info("===================")

            # Log du XML Brut en DEBUG
            result_xml_str = getattr(result, "resultXml", None)
            if result_xml_str:
                logger.debug(f"=== RAW XML ===\n{result_xml_str}\n===============")

            # Gestion centralisée des erreurs métier Sage
            if status != 1:
                full_message = " | ".join(extracted_messages) if extracted_messages else "Erreur silencieuse renvoyée par Sage"
                logger.error(f"Sage X3 retourne une erreur (status={status}, code={status_code}) : {full_message}")
                raise RuntimeError(f"Statut {status} (Code {status_code}) : {full_message}")

            return result

        except Fault as e:
            logger.error(f"SOAP Fault ({operation}) : {e}")
            raise RuntimeError(f"Erreur de communication SOAP : {e}")
        except RuntimeError:
            raise  # On laisse passer l'erreur métier Sage levée plus haut
        except Exception as e:
            logger.error(f"Erreur inattendue appel SOAP {operation} : {e}")
            raise

    def call_read(self, pool: str, public_name: str, object_keys: List[Dict[str, str]]) -> Any:
        return self._execute("read", pool, public_name, object_keys)

    def call_query(
        self,
        pool: str,
        public_name: str,
        object_keys: Optional[List[Dict[str, str]]] = None,
        list_size: int = 300
    ) -> Any:
        """
        Appelle la méthode 'query' pour lister avec construction explicite du type Zeep.
        """
        if object_keys is None:
            object_keys = []

        # Instanciation explicite des types SOAP Zeep
        try:
            Param = self.client.get_type("ns0:CAdxParamKeyValue")
            Array = self.client.get_type("ns0:ArrayOfCAdxParamKeyValue")
        except Exception:
            Param = self.client.get_type("CAdxParamKeyValue")
            Array = self.client.get_type("ArrayOfCAdxParamKeyValue")

        if object_keys:
            params = [Param(key=k["key"], value=k["value"]) for k in object_keys]
        else:
            params = [Param(key="", value="")]

        array = Array(params)

        return self._execute("query", pool, public_name, array, list_size)

    def parse_result_xml(self, result: Any) -> Optional[ET.Element]:
        """
        Extrait et parse la balise resultXml. Les erreurs ont déjà été vérifiées par _execute.
        """
        result_xml_str = getattr(result, "resultXml", None)
        if not result_xml_str:
            logger.warning("resultXml vide dans la réponse SOAP")
            return None

        return ET.fromstring(result_xml_str)